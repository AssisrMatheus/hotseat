"""Finding a game's save folders. Every source only proposes candidates (invariants S3 and S7).

Three sources:

1. Ludusavi, when installed. Its manifest is built from PCGamingWiki and already maps Windows paths
   into Proton prefixes. It matches Steam games by app id and non-Steam games only by title.
   https://github.com/mtkennerly/ludusavi
2. An AI agent (Claude Code, Codex or Antigravity), headless and read-only, run by `agents.py`.
   The one that shines for non-Steam games: it reads the executable path and launcher configs,
   searches the web and checks the disk.
3. A session diff: files that changed under the game's prefix, install folder and the usual
   Linux places while it ran. Catches what the other two miss.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from . import agents
from .context import GameContext
from .errors import DiscoveryError, InvalidRootError
from .fsops import is_within
from .roots import collapse, game_files, holds_game, validate_root
from .selection import clean
from .state import Candidate, new_candidate
from .steam import SteamLayout, is_shortcut

logger = logging.getLogger("hotseat")

LUDUSAVI_TIMEOUT_SECONDS = 180
FLATPAK_INFO_TIMEOUT_SECONDS = 30
SCAN_MAX_DEPTH = 7
SCAN_MAX_FILES = 250_000

# Paths that change on every launch of any game and are never saves.
NOISE_PATTERNS = (
    re.compile(r"/AppData/Local/Temp(/|$)"),
    re.compile(r"/(D3DSCache|NVIDIA|NVIDIA Corporation|Microsoft|CrashDumps|INetCache)(/|$)"),
    re.compile(r"/(shadercache|shader_cache|GPUCache|ShaderCache|DXCache|GLCache)(/|$)", re.IGNORECASE),
    re.compile(r"/drive_c/(windows|Program Files|Program Files \(x86\)|ProgramData)(/|$)"),
    re.compile(r"\.(log|tmp|lock|pid)$", re.IGNORECASE),
    re.compile(r"/(pfx\.lock|tracked_files|version|config_info)$"),
)
# Folders under home that are never one game's saves, or are far too large to scan.
HOME_SCAN_EXCLUDES = (".local/share/Steam", ".local/share/Trash", ".local/share/flatpak", ".steam", ".cache", ".var")


def _candidates(
    found: list[Candidate], layout: SteamLayout, context: GameContext, protected: Sequence[Path]
) -> list[Candidate]:
    """Validate every proposed path (S3) and drop nested duplicates, keeping the outer folder. A
    folder that holds the game itself is kept only with file patterns: without them it could
    never be confirmed (S8), so offering it would only lead to an error."""
    valid: dict[str, Candidate] = {}
    files = game_files(context, layout)
    for candidate in found:
        try:
            path = validate_root(candidate["path"], layout, context.app_id, protected, context.allowed_bases())
        except InvalidRootError as error:
            logger.info("discovery(%s): dropped %s: %s", candidate["source"], candidate["path"], error)
            continue
        if path not in valid:
            try:
                include = clean(candidate["include"])
            except InvalidRootError as error:
                logger.info("discovery(%s): dropped patterns for %s: %s", candidate["source"], path, error)
                include = []
            if not include and holds_game(path, files):
                logger.info("discovery(%s): dropped %s: holds the game and has no file patterns", candidate["source"], path)
                continue
            valid[path] = new_candidate(
                path, candidate["source"], candidate["note"], candidate["kind"], candidate["confidence"], include
            )
    return [valid[path] for path in collapse(list(valid))]


def _folder_candidates(
    files: list[str], source: str, note: str, confidence: str, context: GameContext, layout: SteamLayout
) -> list[Candidate]:
    """One candidate per folder holding a found file. A folder that holds the game itself gets
    patterns naming exactly the files found there, so only those are ever kept per player (S8)."""
    by_folder: dict[str, list[str]] = {}
    for file in files:
        path = Path(file)
        by_folder.setdefault(str(path.parent), []).append(path.name)
    own = game_files(context, layout)
    return [
        new_candidate(
            folder,
            source,
            note,
            confidence=confidence,
            include=sorted(f"/{name}" for name in set(names)) if holds_game(folder, own) else [],
        )
        for folder, names in by_folder.items()
    ]


# --- Ludusavi -------------------------------------------------------------------------------


def ludusavi_command(home: Path) -> list[str] | None:
    binary = agents.resolve_binary("ludusavi", home)
    if binary:
        return [binary]
    flatpak = shutil.which("flatpak")
    if flatpak:
        listed = subprocess.run(
            [flatpak, "info", "com.github.mtkennerly.ludusavi"],
            capture_output=True, text=True, check=False, timeout=FLATPAK_INFO_TIMEOUT_SECONDS,
        )  # fmt: skip
        if listed.returncode == 0:
            return [flatpak, "run", "com.github.mtkennerly.ludusavi"]
    return None


def _run_json(command: list[str], timeout: int) -> dict[str, object]:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise DiscoveryError(f"{Path(command[0]).name} could not run: {error}") from error
    if not result.stdout.strip():
        # `ludusavi find` exits non-zero with no output when nothing matches.
        if result.returncode != 0 and "find" in command:
            return {}
        raise DiscoveryError(f"Ludusavi returned nothing: {result.stderr.strip()[:300]}")
    try:
        parsed = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise DiscoveryError(f"Ludusavi returned no JSON: {result.stderr.strip()[:300]}") from error
    if not isinstance(parsed, dict):
        raise DiscoveryError("Ludusavi returned an unexpected shape.")
    return parsed


def discover_ludusavi(context: GameContext, layout: SteamLayout, protected: Sequence[Path]) -> list[Candidate]:
    command = ludusavi_command(layout.home)
    if command is None:
        raise DiscoveryError("Ludusavi isn't installed. Install it from Discover (Flatpak) or put it on PATH.")
    # A shortcut's app id means nothing to Ludusavi; its title is the best key it has.
    lookup = ["--normalized", context.name] if is_shortcut(context.app_id) else ["--steam-id", context.app_id]
    games = _run_json([*command, "find", "--api", *lookup], LUDUSAVI_TIMEOUT_SECONDS).get("games")
    if not isinstance(games, dict) or not games:
        return []
    title = next(iter(games))
    prefixes = [arg for prefix in context.prefixes[:1] for arg in ("--wine-prefix", prefix)]
    preview = [*command, "backup", "--preview", "--api", "--force", "--no-cloud-sync", *prefixes, title]
    game = _run_json(preview, LUDUSAVI_TIMEOUT_SECONDS).get("games")
    files: list[str] = []
    if isinstance(game, dict):
        entry = game.get(title)
        if isinstance(entry, dict) and isinstance(entry.get("files"), dict):
            files = list(entry["files"].keys())
    note = f"Ludusavi knows this game as “{title}”."
    proposed = _folder_candidates(files, "ludusavi", note, "high", context, layout)
    return _candidates(proposed, layout, context, protected)


# --- Session diff ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ScanArea:
    path: Path
    excludes: tuple[Path, ...] = ()


def scan_areas(context: GameContext, layout: SteamLayout) -> list[ScanArea]:
    areas = [ScanArea(Path(prefix) / "drive_c" / "users") for prefix in context.prefixes]
    areas.extend(ScanArea(Path(folder)) for folder in context.steam_cloud_dirs)
    if context.install_dir:
        areas.append(ScanArea(Path(context.install_dir)))
    excludes = tuple(layout.home / relative for relative in HOME_SCAN_EXCLUDES) + layout.roots
    for relative in (".local/share", ".config", "Documents"):
        areas.append(ScanArea(layout.home / relative, excludes))
    return [area for area in areas if area.path.is_dir()]


def scan(areas: list[ScanArea], protected: Sequence[Path]) -> dict[str, list[int]]:
    """Path → [mtime_ns, size] for files under the areas, bounded in depth and count. Hotseat's own
    folders are skipped: the vault may sit in a scanned place such as ~/Documents."""
    seen: dict[str, list[int]] = {}
    for area in areas:
        base_depth = len(area.path.parts)
        for dirpath, dirnames, filenames in os.walk(area.path, followlinks=False):
            current = Path(dirpath)
            if len(current.parts) - base_depth >= SCAN_MAX_DEPTH or any(
                is_within(current, excluded) for excluded in (*area.excludes, *protected)
            ):
                dirnames.clear()
                continue
            for name in filenames:
                full = current / name
                try:
                    info = full.lstat()
                except OSError:
                    continue
                seen[str(full)] = [info.st_mtime_ns, info.st_size]
                if len(seen) >= SCAN_MAX_FILES:
                    logger.warning("session scan stopped at %d files", SCAN_MAX_FILES)
                    return seen
    return seen


def baseline_path(data_dir: Path, app_id: str) -> Path:
    return data_dir / "baselines" / f"{app_id}.json"


def record_baseline(context: GameContext, layout: SteamLayout, data_dir: Path, protected: Sequence[Path]) -> int:
    snapshot = scan(scan_areas(context, layout), protected)
    target = baseline_path(data_dir, context.app_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(snapshot), encoding="utf-8")
    return len(snapshot)


def changed_since_baseline(
    context: GameContext, layout: SteamLayout, data_dir: Path, protected: Sequence[Path]
) -> list[str]:
    source = baseline_path(data_dir, context.app_id)
    if not source.exists():
        raise DiscoveryError("No baseline was recorded before the session.")
    before: dict[str, list[int]] = json.loads(source.read_text(encoding="utf-8"))
    after = scan(scan_areas(context, layout), protected)
    changed = [path for path, stamp in after.items() if before.get(path) != stamp]
    return [path for path in changed if not any(pattern.search(path) for pattern in NOISE_PATTERNS)]


def discover_session(
    context: GameContext, layout: SteamLayout, data_dir: Path, protected: Sequence[Path]
) -> list[Candidate]:
    changed = changed_since_baseline(context, layout, data_dir, protected)
    baseline_path(data_dir, context.app_id).unlink(missing_ok=True)
    note = f"{len(changed)} file(s) changed here during the last session."
    proposed = _folder_candidates(changed, "session", note, "medium", context, layout)
    return _candidates(proposed, layout, context, protected)


# --- AI agent -------------------------------------------------------------------------------


def discover_agent(
    context: GameContext,
    kind: str,
    overrides: dict[str, str],
    layout: SteamLayout,
    protected: Sequence[Path],
    token: agents.CancelToken,
    language: str = agents.DEFAULT_LANGUAGE,
) -> tuple[list[Candidate], str]:
    """Ask an agent; return its validated candidates and its notes for the player."""
    answer = agents.ask(kind, context, layout.home, overrides, token, language)
    proposed = [
        new_candidate(
            found.path,
            f"agent:{kind}",
            " ".join(part for part in (found.reason, found.source_url) if part),
            kind=found.kind,
            confidence=found.confidence,
            include=list(found.include),
        )
        for found in answer.paths
        if Path(found.path).exists()  # the prompt asks for verified folders; hold it to that
    ]
    return _candidates(proposed, layout, context, protected), answer.notes
