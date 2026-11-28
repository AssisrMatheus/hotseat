"""Which paths may be a save root (invariant S3).

A root is replaced wholesale during a swap, so a root that's too broad (a whole prefix, `AppData`,
`~/.config`) would swap far more than one game's saves. Every candidate from every source, and
every root the owner confirms, goes through `validate_root`.
"""

from __future__ import annotations

from pathlib import Path

from .errors import InvalidRootError
from .fsops import is_within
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


def validate_root(raw: str, layout: SteamLayout, app_id: str, data_dir: Path) -> str:
    """Return the normalised root, or raise InvalidRootError saying why it can't be one."""
    path = Path(raw).expanduser()
    if not path.is_absolute():
        raise InvalidRootError(f"{raw} is not an absolute path.")
    resolved = path.resolve()
    allowed_bases = [layout.home.resolve(), *layout.libraries]
    if not any(is_within(resolved, base) for base in allowed_bases):
        raise InvalidRootError(f"{resolved} is outside your home folder and Steam libraries.")
    if resolved in _shared_dirs(layout, app_id):
        raise InvalidRootError(f"{resolved} is shared by many games; pick the game's own folder inside it.")
    data = data_dir.resolve()
    if is_within(resolved, data) or is_within(data, resolved):
        raise InvalidRootError(f"{resolved} overlaps Hotseat's own data folder.")
    return str(resolved)


def collapse(paths: list[str]) -> list[str]:
    """Drop any path inside another path in the list, and duplicates."""
    unique = sorted(set(paths), key=lambda value: (len(Path(value).parts), value))
    kept: list[str] = []
    for candidate in unique:
        if not any(is_within(Path(candidate), Path(parent)) for parent in kept):
            kept.append(candidate)
    return sorted(kept)
