"""Finding a game's save folders. Every source only proposes candidates (invariants S3 and S7).

Three sources, in the order the UI offers them:

1. Ludusavi, when installed. Its manifest is built from PCGamingWiki and already maps Windows paths
   into Proton prefixes, so it is the most reliable source. https://github.com/mtkennerly/ludusavi
2. A session diff: files that changed under the likely places while the game ran. Catches games
   Ludusavi doesn't know.
3. An AI agent (Claude Code or Codex, headless). It searches the web, may read the disk, and must
   answer with JSON. It gets no tool that can write files.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .errors import DiscoveryError, InvalidRootError
from .fsops import is_within
from .roots import collapse, validate_root
from .state import Candidate
from .steam import SteamLayout

logger = logging.getLogger("hotseat")

LUDUSAVI_TIMEOUT_SECONDS = 180
AGENT_TIMEOUT_SECONDS = 600
SCAN_MAX_DEPTH = 7
SCAN_MAX_FILES = 250_000
AGENT_LISTING_MAX_ENTRIES = 400
AGENT_LISTING_DEPTH = 3
AGENT_NAMES = ("claude", "codex")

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


def _which(name: str, home: Path) -> str | None:
    """`shutil.which`, plus the user-level folders the Decky backend's PATH usually lacks."""
    found = shutil.which(name)
    if found:
        return found
    for folder in (".local/bin", ".cargo/bin", ".npm-global/bin", ".claude/local", ".bun/bin"):
        candidate = home / folder / name
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def _candidates(paths: list[str], source: str, note: str, layout: SteamLayout, app_id: str, data_dir: Path) -> list[Candidate]:
    valid: list[str] = []
    for raw in paths:
        try:
            valid.append(validate_root(raw, layout, app_id, data_dir))
        except InvalidRootError as error:
            logger.info("discovery(%s): dropped %s: %s", source, raw, error)
    return [Candidate(path=path, source=source, note=note) for path in collapse(valid)]


def _parent_dirs(files: list[str]) -> list[str]:
    return [str(Path(file).parent) for file in files]


# --- Ludusavi -------------------------------------------------------------------------------


def ludusavi_command(home: Path) -> list[str] | None:
    binary = _which("ludusavi", home)
    if binary:
        return [binary]
    flatpak = shutil.which("flatpak")
    if flatpak:
        listed = subprocess.run(
            [flatpak, "info", "com.github.mtkennerly.ludusavi"], capture_output=True, text=True, check=False, timeout=30
        )
        if listed.returncode == 0:
            return [flatpak, "run", "com.github.mtkennerly.ludusavi"]
    return None


def _run_json(command: list[str], timeout: int) -> dict[str, object]:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise DiscoveryError(f"{Path(command[0]).name} could not run: {error}") from error
    try:
        parsed = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise DiscoveryError(f"{Path(command[0]).name} returned no JSON: {result.stderr.strip()[:300]}") from error
    if not isinstance(parsed, dict):
        raise DiscoveryError("Ludusavi returned an unexpected shape.")
    return parsed


def discover_ludusavi(app_id: str, layout: SteamLayout, data_dir: Path) -> list[Candidate]:
    command = ludusavi_command(layout.home)
    if command is None:
        raise DiscoveryError("Ludusavi isn't installed. Install it from Discover (Flatpak) or put it on PATH.")
    found = _run_json([*command, "find", "--api", "--steam-id", app_id], LUDUSAVI_TIMEOUT_SECONDS)
    games = found.get("games")
    if not isinstance(games, dict) or not games:
        return []
    title = next(iter(games))
    preview = [*command, "backup", "--preview", "--api", "--force", "--no-cloud-sync", title]
    prefix = layout.prefix_for(app_id)
    if prefix is not None:
        preview[len(command) + 1 : len(command) + 1] = ["--wine-prefix", str(prefix)]
    output = _run_json(preview, LUDUSAVI_TIMEOUT_SECONDS)
    game = output.get("games", {})
    files: list[str] = []
    if isinstance(game, dict):
        entry = game.get(title)
        if isinstance(entry, dict) and isinstance(entry.get("files"), dict):
            files = list(entry["files"].keys())
    note = f"Ludusavi knows this game as “{title}”."
    return _candidates(_parent_dirs(files), "ludusavi", note, layout, app_id, data_dir)


# --- Session diff ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ScanArea:
    path: Path
    excludes: tuple[Path, ...] = ()


def scan_areas(app_id: str, layout: SteamLayout) -> list[ScanArea]:
    areas: list[ScanArea] = []
    prefix = layout.prefix_for(app_id)
    if prefix is not None:
        areas.append(ScanArea(prefix / "drive_c" / "users" / "steamuser"))
    areas.extend(ScanArea(folder) for folder in layout.userdata_dirs_for(app_id))
    excludes = tuple(layout.home / relative for relative in HOME_SCAN_EXCLUDES) + layout.roots
    for relative in (".local/share", ".config", "Documents"):
        areas.append(ScanArea(layout.home / relative, excludes))
    return [area for area in areas if area.path.is_dir()]


def scan(areas: list[ScanArea], data_dir: Path) -> dict[str, list[int]]:
    """Path → [mtime_ns, size] for files under the areas, bounded in depth and count."""
    seen: dict[str, list[int]] = {}
    for area in areas:
        base_depth = len(area.path.parts)
        for dirpath, dirnames, filenames in os.walk(area.path, followlinks=False):
            current = Path(dirpath)
            if len(current.parts) - base_depth >= SCAN_MAX_DEPTH or any(
                is_within(current, excluded) for excluded in (*area.excludes, data_dir)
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


def record_baseline(app_id: str, layout: SteamLayout, data_dir: Path) -> int:
    snapshot = scan(scan_areas(app_id, layout), data_dir)
    target = baseline_path(data_dir, app_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(snapshot), encoding="utf-8")
    return len(snapshot)


def changed_since_baseline(app_id: str, layout: SteamLayout, data_dir: Path) -> list[str]:
    source = baseline_path(data_dir, app_id)
    if not source.exists():
        raise DiscoveryError("No baseline was recorded before the session.")
    before: dict[str, list[int]] = json.loads(source.read_text(encoding="utf-8"))
    after = scan(scan_areas(app_id, layout), data_dir)
    changed = [path for path, stamp in after.items() if before.get(path) != stamp]
    return [path for path in changed if not any(pattern.search(path) for pattern in NOISE_PATTERNS)]


def discover_session(app_id: str, layout: SteamLayout, data_dir: Path) -> list[Candidate]:
    changed = changed_since_baseline(app_id, layout, data_dir)
    baseline_path(data_dir, app_id).unlink(missing_ok=True)
    note = f"{len(changed)} file(s) changed here during the last session."
    return _candidates(_parent_dirs(changed), "session", note, layout, app_id, data_dir)


# --- AI agent -------------------------------------------------------------------------------

AGENT_SCHEMA = {
    "type": "object",
    "properties": {
        "paths": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"path": {"type": "string"}, "reason": {"type": "string"}},
                "required": ["path", "reason"],
            },
        }
    },
    "required": ["paths"],
}


def _listing(root: Path) -> list[str]:
    entries: list[str] = []
    base_depth = len(root.parts)
    for dirpath, dirnames, _ in os.walk(root, followlinks=False):
        current = Path(dirpath)
        if len(current.parts) - base_depth >= AGENT_LISTING_DEPTH:
            dirnames.clear()
        entries.extend(str(current / name) + "/" for name in sorted(dirnames))
        if len(entries) >= AGENT_LISTING_MAX_ENTRIES:
            break
    return entries[:AGENT_LISTING_MAX_ENTRIES]


def agent_prompt(app_id: str, name: str, layout: SteamLayout) -> str:
    prefix = layout.prefix_for(app_id)
    userdata = layout.userdata_dirs_for(app_id)
    lines = [
        f"Find where the game “{name}” (Steam app id {app_id}) keeps its save files on this Linux machine.",
        "Search the web (PCGamingWiki first) for its save location on Windows and Linux, then map it",
        "to the real folders below. Only answer with folders that hold this game's saves, never a",
        "folder shared by many games (AppData, Documents, the prefix itself).",
        "",
        f"Home: {layout.home}",
        f"Proton prefix (folder containing drive_c): {prefix or 'none: the game may be native Linux'}",
        "Steam Cloud local folders for this game: " + (", ".join(map(str, userdata)) or "none"),
    ]
    if prefix is not None:
        lines += ["", "Existing folders in the prefix's user folder:"]
        lines += _listing(prefix / "drive_c" / "users" / "steamuser")
    lines += [
        "",
        'Answer with JSON only: {"paths": [{"path": "<absolute path on this machine>", "reason": "<short>"}]}.',
        "Only include paths that exist on this machine. Do not create, change or delete any file.",
    ]
    return "\n".join(lines)


def agent_command(kind: str, home: Path, prompt: str, output_file: Path) -> list[str]:
    """The headless command for each agent. Neither gets a tool that can write (invariant S7)."""
    if kind == "claude":
        binary = _which("claude", home)
        if binary:
            return [
                binary, "-p", prompt,
                "--output-format", "json",
                "--json-schema", json.dumps(AGENT_SCHEMA),
                "--tools", "WebSearch,WebFetch,Read,Glob,Grep",
            ]  # fmt: skip
    if kind == "codex":
        binary = _which("codex", home)
        if binary:
            return [
                binary, "--search", "exec",
                "--sandbox", "read-only",
                "--skip-git-repo-check",
                "--ephemeral",
                "--output-last-message", str(output_file),
                prompt,
            ]  # fmt: skip
    raise DiscoveryError(f"The {kind} CLI isn't installed or isn't on PATH.")


def available_agents(home: Path) -> list[str]:
    return [name for name in AGENT_NAMES if _which(name, home)]


def parse_agent_output(text: str) -> list[str]:
    """Pull the `paths` list out of an agent's answer, tolerating prose or a JSON envelope around it."""
    candidates: list[object] = []
    try:
        candidates.append(json.loads(text))
    except json.JSONDecodeError:
        pass
    candidates.extend(_json_objects(text))
    for parsed in candidates:
        if isinstance(parsed, dict):
            # Claude's `--output-format json` envelope carries the answer in one of these.
            for key in ("structured_output", "result"):
                inner = parsed.get(key)
                if isinstance(inner, str):
                    found = parse_agent_output(inner)
                    if found:
                        return found
                elif isinstance(inner, dict):
                    parsed = inner
                    break
            paths = parsed.get("paths")
            if isinstance(paths, list):
                return [item["path"] for item in paths if isinstance(item, dict) and isinstance(item.get("path"), str)]
    return []


def _json_objects(text: str) -> list[object]:
    found: list[object] = []
    decoder = json.JSONDecoder()
    index = text.find("{")
    while index != -1:
        try:
            parsed, end = decoder.raw_decode(text, index)
            found.append(parsed)
            index = text.find("{", end)
        except json.JSONDecodeError:
            index = text.find("{", index + 1)
    return found


def discover_agent(app_id: str, name: str, kind: str, layout: SteamLayout, data_dir: Path) -> list[Candidate]:
    if kind == "auto":
        agents = available_agents(layout.home)
        if not agents:
            raise DiscoveryError("Neither the claude nor the codex CLI is installed.")
        kind = agents[0]
    with tempfile.TemporaryDirectory(prefix="hotseat-agent-") as workdir:
        output_file = Path(workdir) / "answer.txt"
        command = agent_command(kind, layout.home, agent_prompt(app_id, name, layout), output_file)
        try:
            result = subprocess.run(
                command, cwd=workdir, capture_output=True, text=True, timeout=AGENT_TIMEOUT_SECONDS, check=False
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise DiscoveryError(f"The {kind} agent didn't finish: {error}") from error
        text = output_file.read_text(encoding="utf-8") if output_file.exists() else result.stdout
    paths = [path for path in parse_agent_output(text) if Path(path).exists()]
    if not paths and result.returncode != 0:
        raise DiscoveryError(f"The {kind} agent failed: {result.stderr.strip()[:300]}")
    return _candidates(paths, f"agent:{kind}", f"Suggested by {kind}.", layout, app_id, data_dir)
