"""Which paths may be a save root (invariant S3).

A root without file patterns is replaced wholesale during a swap, so a root that's too broad (a
whole prefix, `AppData`, `~/.config`) would swap far more than one game's saves. Every candidate
from every source, and every root the owner confirms, goes through `validate_root`. A root that
holds the game itself also needs patterns (`Engine.confirm_roots`, `hotseat.selection`).
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from .errors import InvalidRootError
from .fsops import is_within
from .context import GameContext
from .steam import SteamLayout

# Folders under a Proton prefix's user folder that hold many games' data, never one game's.
PREFIX_SHARED_DIRS = (
    "",
    "AppData",
    "AppData/Roaming",
    "AppData/Local",
    "AppData/LocalLow",
    "Documents",
    "My Documents",
    "Documents/My Games",
    "Saved Games",
    "Desktop",
)
HOME_SHARED_DIRS = (
    "",
    ".local",
    ".local/share",
    ".config",
    ".cache",
    "Documents",
    "Documents/My Games",
    "Desktop",
    "Downloads",
    ".steam",
    ".var",
    ".var/app",
)


def _shared_dirs(layout: SteamLayout, app_id: str) -> set[Path]:
    shared = {layout.home / relative for relative in HOME_SHARED_DIRS}
    for root in layout.roots:
        shared.update({root, root / "userdata"})
        userdata = root / "userdata"
        if userdata.is_dir():
            shared.update(account for account in userdata.iterdir())
    for library in layout.libraries:
        steamapps = library / "steamapps"
        shared.update({library, steamapps, steamapps / "common", steamapps / "compatdata"})
        compat = steamapps / "compatdata" / app_id
        prefix_user = compat / "pfx" / "drive_c" / "users" / "steamuser"
        shared.update({compat, compat / "pfx", compat / "pfx" / "drive_c", prefix_user.parent})
        shared.update(prefix_user / relative for relative in PREFIX_SHARED_DIRS)
    return {path.resolve() for path in shared}


def _is_shared_prefix_dir(path: Path) -> bool:
    """Any Wine prefix's shared folders, wherever the prefix lives (Heroic, Lutris, Bottles…)."""
    parts = path.parts
    if "drive_c" not in parts:
        return (path / "drive_c").is_dir()  # the prefix itself
    index = len(parts) - 1 - parts[::-1].index("drive_c")
    inside = parts[index + 1 :]
    if len(inside) == 0 or inside in (("users",), ("users", "Public")):
        return True
    if len(inside) >= 2 and inside[0] == "users":
        relative = "/".join(inside[2:])
        return relative in PREFIX_SHARED_DIRS
    return inside[0] in ("windows", "ProgramData") and len(inside) <= 1


def validate_root(
    raw: str, layout: SteamLayout, app_id: str, protected: Sequence[Path], extra_bases: list[Path] | None = None
) -> str:
    """Return the normalised root, or raise InvalidRootError saying why it can't be one.

    `protected` are Hotseat's own folders (its data folder and the vault, which may be somewhere
    synced): a root may not be inside one or contain one, or a swap would move Hotseat's backups.
    `extra_bases` are folders outside home and the Steam libraries that belong to this game (its
    install folder on another drive, its prefix): saves may live there too."""
    path = Path(raw).expanduser()
    if not path.is_absolute():
        raise InvalidRootError(f"{raw} is not an absolute path.")
    resolved = path.resolve()
    allowed_bases = [layout.home.resolve(), *layout.libraries, *(base.resolve() for base in extra_bases or [])]
    if not any(is_within(resolved, base) for base in allowed_bases):
        raise InvalidRootError(f"{resolved} is outside your home folder, Steam libraries and this game's folders.")
    if resolved in _shared_dirs(layout, app_id) or _is_shared_prefix_dir(resolved):
        raise InvalidRootError(f"{resolved} is shared by many games; pick the game's own folder inside it.")
    for own in protected:
        mine = own.resolve()
        if is_within(resolved, mine) or is_within(mine, resolved):
            raise InvalidRootError(f"{resolved} overlaps Hotseat's own folder {mine}.")
    return str(resolved)


def collapse(paths: list[str]) -> list[str]:
    """Drop any path inside another path in the list, and duplicates."""
    unique = sorted(set(paths), key=lambda value: (len(Path(value).parts), value))
    kept: list[str] = []
    for candidate in unique:
        if not any(is_within(Path(candidate), Path(parent)) for parent in kept):
            kept.append(candidate)
    return sorted(kept)


def game_files(context: GameContext, layout: SteamLayout) -> list[Path]:
    """The game's own executable and install folder, from every source that knows them."""
    install = layout.install_dir_for(context.app_id)
    found = [context.executable, context.install_dir, str(install) if install is not None else ""]
    return [Path(path) for path in found if path]


def holds_game(root: str, files: Sequence[Path]) -> bool:
    """Whether `root` contains the game itself. Such a root is only ever managed with file
    patterns (invariant S8): whole, it would back up and swap the game's own files."""
    return any(is_within(path.resolve(), Path(root).resolve()) for path in files)

