"""The vault: a local git repository holding every profile's saves and their history.

Layout: `<app_id>/<profile_id>/<root_key>/…` with `<app_id>/roots.json` mapping each root key back
to its live path. Git gives a restore point per session for free and deduplicates unchanged files.
History is append-only (invariant S5): this module never resets, rebases or deletes commits.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path

from .errors import NoSavesError, VaultError
from .fsops import copy_selected, remove_tree, tree_digests
from .selection import Selection

GIT_TIMEOUT_SECONDS = 120
ROOT_KEY_HASH_LENGTH = 12
PROFILE_MARKER = ".hotseat-profile"
# Commits are authored locally by Hotseat; nothing here is ever pushed.
GIT_IDENTITY = ("-c", "user.name=Hotseat", "-c", "user.email=hotseat@localhost")
GIT_SAFE_CONFIG = ("-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", "-c", "core.hooksPath=/dev/null")


@dataclass(frozen=True)
class RestorePoint:
    commit: str
    timestamp: int
    message: str


def root_key(live_path: str) -> str:
    """Stable folder name for a live root, independent of the order roots were confirmed in."""
    digest = hashlib.sha256(live_path.encode("utf-8")).hexdigest()[:ROOT_KEY_HASH_LENGTH]
    return f"r-{digest}"


def _write_marker(folder: Path, selections: Mapping[str, Selection]) -> None:
    marker = {
        "roots": list(selections),
        "filters": {root: sel.patterns for root, sel in selections.items() if sel.patterns},
    }
    folder.mkdir(parents=True, exist_ok=True)
    (folder / PROFILE_MARKER).write_text(json.dumps(marker, sort_keys=True) + "\n", encoding="utf-8")


class Vault:
    def __init__(self, path: Path) -> None:
        self.path = path

    def _git(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        try:
            result = subprocess.run(
                ["git", *GIT_IDENTITY, *GIT_SAFE_CONFIG, "-C", str(self.path), *args],
                capture_output=True,
                text=True,
                timeout=GIT_TIMEOUT_SECONDS,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise VaultError(f"git {args[0]} could not run: {error}") from error
        if check and result.returncode != 0:
            raise VaultError(f"git {args[0]} failed: {result.stderr.strip()}")
        return result

    def ensure(self) -> None:
        if (self.path / ".git").is_dir():
            return
        self.path.mkdir(parents=True, exist_ok=True)
        self._git("init", "-q", "-b", "main")
        (self.path / "README.txt").write_text(
            "Hotseat vault. Every profile's saves, one commit per snapshot.\n"
            "Managed by Hotseat; edit through the plugin or `hotseat`, not by hand.\n",
            encoding="utf-8",
        )
        self._git("add", "README.txt")
        self._git("commit", "-q", "-m", "init vault")

    def profile_dir(self, app_id: str, profile_id: str) -> Path:
        return self.path / app_id / profile_id

    def has_profile_data(self, app_id: str, profile_id: str) -> bool:
        return (self.profile_dir(app_id, profile_id) / PROFILE_MARKER).exists()

    def write_roots_map(self, app_id: str, roots: list[str]) -> None:
        mapping = {root_key(root): root for root in roots}
        target = self.path / app_id / "roots.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        existing: dict[str, str] = {}
        if target.exists():
            existing = json.loads(target.read_text(encoding="utf-8"))
        # Keep old keys: earlier commits still hold folders for roots that were since removed.
        existing.update(mapping)
        target.write_text(json.dumps(existing, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    def store(
        self,
        app_id: str,
        profile_id: str,
        roots: list[str],
        message: str,
        filters: Mapping[str, Sequence[str]] | None = None,
    ) -> str | None:
        """Copy the live roots (only their selected files, for a root with patterns) into the
        profile's folder and commit. Returns the new commit, or None when nothing changed. Raises
        if the stored bytes don't match the live ones."""
        self.ensure()
        self.write_roots_map(app_id, roots)
        destination = self.profile_dir(app_id, profile_id)
        selections = {root: Selection((filters or {}).get(root, ())) for root in roots}
        for root in roots:
            folder = destination / root_key(root)
            remove_tree(folder)
            copy_selected(Path(root), folder, selections[root])
        _write_marker(destination, selections)
        for root in roots:
            if tree_digests(Path(root), selections[root]) != tree_digests(destination / root_key(root)):
                raise VaultError(f"the vault copy of {root} does not match the live files")
        return self._commit_paths(message, f"{app_id}/roots.json", f"{app_id}/{profile_id}")

    def _commit_paths(self, message: str, *paths: str) -> str | None:
        # A game's .gitignore must never exclude a selected save from its restore point.
        self._git("add", "-A", "-f", "--", *paths)
        status = self._git("status", "--porcelain", "--", *paths)
        if not status.stdout.strip():
            return None
        self._git("commit", "-q", "-m", message, "--", *paths)
        return self.head()

    @contextmanager
    def moving_saves(
        self,
        app_id: str,
        source: str,
        target: str,
        roots: list[str],
        filters: Mapping[str, Sequence[str]],
        message: str,
    ) -> Iterator[Path]:
        """Commit both profiles together. Keep their previous trees until the live handoff succeeds."""
        selections = {root: Selection(filters.get(root, ())) for root in roots}
        origin = self.profile_dir(app_id, source)
        destination = self.profile_dir(app_id, target)
        if not self.has_profile_data(app_id, source):
            raise NoSavesError("The source profile has no saves to move for this game.")
        if not self.is_clean(app_id, source) or not self.is_clean(app_id, target):
            raise VaultError("The vault has uncommitted changes. Check the backups before moving saves.")
        paths = (f"{app_id}/{source}", f"{app_id}/{target}")
        expected = {
            root_key(root): tree_digests(origin / root_key(root), selection)
            for root, selection in selections.items()
        }
        if not any(expected.values()):
            raise NoSavesError("The source profile has no saves to move for this game.")

        # Keep removed roots in their original profiles. Only the current roots and their
        # marker participate, even if an earlier restore point used different folders or filters.
        with tempfile.TemporaryDirectory(dir=self.path, prefix=".move-") as temporary:
            held = Path(temporary)
            staging_started = False
            try:
                with ExitStack() as undo:
                    for folder in (origin, destination):
                        before = held / folder.name
                        before.mkdir()
                        for key in (*expected, PROFILE_MARKER):
                            path = folder / key
                            if path.exists() or path.is_symlink():
                                path.rename(before / key)
                                undo.callback((before / key).rename, path)
                            undo.callback(remove_tree, path)
                        _write_marker(folder, selections)

                    for root, selection in selections.items():
                        key = root_key(root)
                        copy_selected(held / source / key, destination / key, selection)
                        if tree_digests(destination / key) != expected[key]:
                            raise VaultError(f"The moved copy of {root} doesn't match the source.")
                    staging_started = True
                    self._commit_paths(message, *paths)
                    yield held
                    undo.pop_all()
            except Exception:
                # A failed swap after the commit needs an append-only reversal. If staging
                # failed earlier, adding the restored files just clears the partial index.
                if staging_started:
                    self._commit_paths(f"Cancelled move · {source} to {target}", *paths)
                raise

    def is_clean(self, app_id: str, profile_id: str) -> bool:
        status = self._git("status", "--porcelain", "--ignored", "--", f"{app_id}/{profile_id}")
        return not status.stdout.strip()

    def head(self) -> str:
        return self._git("rev-parse", "HEAD").stdout.strip()

    def history(self, app_id: str, profile_id: str, limit: int) -> list[RestorePoint]:
        if not (self.path / ".git").is_dir():
            return []
        result = self._git(
            "log", f"-n{limit}", "--format=%H%x09%ct%x09%s", "--", f"{app_id}/{profile_id}"
        )
        points: list[RestorePoint] = []
        for line in result.stdout.splitlines():
            commit, timestamp, message = line.split("\t", 2)
            points.append(RestorePoint(commit=commit, timestamp=int(timestamp), message=message))
        return points

    def rollback(self, app_id: str, profile_id: str, commit: str, message: str) -> str | None:
        """Make the profile's folder equal to its content at `commit`, as a new commit (S5)."""
        self.ensure()
        known = {point.commit for point in self.history(app_id, profile_id, limit=10_000)}
        if commit not in known:
            raise VaultError("That restore point doesn't belong to this game and profile.")
        relative = f"{app_id}/{profile_id}"
        remove_tree(self.path / relative)
        self._git("checkout", commit, "--", relative)
        self._git("add", "-A", "--", relative)
        status = self._git("status", "--porcelain", "--", relative)
        if not status.stdout.strip():
            return None
        self._git("commit", "-q", "-m", message, "--", relative)
        return self.head()
