"""Everything known about where a game lives on this machine, gathered once at first launch.

For a Steam game this comes from its appmanifest. For a non-Steam shortcut it comes from what the
frontend reads out of Steam (target, start folder, launch options, compatibility tool), plus what
can be inferred from those paths: a Wine prefix the executable sits in, a `WINEPREFIX=` in the
launch options, and the prefix folders of other launchers (Heroic, Lutris, NonSteamLaunchers).
The AI agent receives this verbatim, and the folders here widen where save roots may live.
"""

from __future__ import annotations

import re
import shlex
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TypedDict

from .steam import SteamLayout, is_shortcut

# Where other launchers keep their Wine prefixes or game installs, relative to home. Listed for
# the agent when they exist; it reads their configs to map a game to its prefix.
LAUNCHER_DIRS = (
    "Games/Heroic",
    "Games/Heroic/Prefixes",
    ".config/heroic/GamesConfig",
    ".var/app/com.heroicgameslauncher.hgl/config/heroic/GamesConfig",
    "Games",
    ".local/share/lutris",
    ".config/lutris/games",
    ".local/share/bottles/bottles",
    ".local/share/Steam/steamapps/compatdata/NonSteamLaunchers/pfx",
)
WINEPREFIX_PATTERN = re.compile(r"""WINEPREFIX=("[^"]+"|'[^']+'|\S+)""")
MAX_PARENT_WALK = 12


class ShortcutDetails(TypedDict, total=False):
    """What the frontend sends about a game from Steam's app details."""

    name: str
    exe: str
    start_dir: str
    launch_options: str
    compat_tool: str


@dataclass(frozen=True)
class GameContext:
    app_id: str
    name: str
    kind: str  # "steam" or "non-steam"
    executable: str = ""
    start_dir: str = ""
    launch_options: str = ""
    compat_tool: str = ""
    install_dir: str = ""
    prefixes: list[str] = field(default_factory=list)
    steam_cloud_dirs: list[str] = field(default_factory=list)
    launcher_dirs: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    def allowed_bases(self) -> list[Path]:
        """Folders outside home and Steam libraries where this game's saves may live (an install on
        another drive, a prefix next to it)."""
        bases = [Path(p) for p in (*self.prefixes, self.install_dir) if p]
        return [base for base in bases if base.is_absolute()]


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _prefix_containing(path: Path) -> Path | None:
    """The Wine prefix (folder holding `drive_c`) that `path` is inside, if any."""
    current = path
    for _ in range(MAX_PARENT_WALK):
        if current.name == "drive_c":
            return current.parent
        if current.parent == current:
            return None
        current = current.parent
    return None


def _prefixes_from_launch_options(options: str) -> list[Path]:
    found: list[Path] = []
    for match in WINEPREFIX_PATTERN.finditer(options):
        try:
            value = shlex.split(match.group(1))[0]
        except ValueError:
            value = _unquote(match.group(1))
        found.append(Path(value).expanduser())
    return found


def build(app_id: str, details: ShortcutDetails, layout: SteamLayout) -> GameContext:
    shortcut = is_shortcut(app_id)
    exe = _unquote(details.get("exe", ""))
    start_dir = _unquote(details.get("start_dir", ""))
    options = details.get("launch_options", "")
    name = details.get("name") or layout.installed_app_name(app_id) or app_id

    install: Path | None
    if shortcut:
        install = Path(start_dir) if start_dir else (Path(exe).parent if exe else None)
    else:
        install = layout.install_dir_for(app_id)

    prefixes: list[Path] = []
    own = layout.prefix_for(app_id)
    if own is not None:
        prefixes.append(own)
    for hint in (Path(exe) if exe else None, Path(start_dir) if start_dir else None):
        if hint is not None:
            inside = _prefix_containing(hint)
            if inside is not None:
                prefixes.append(inside)
    prefixes.extend(_prefixes_from_launch_options(options))
    unique_prefixes = list(dict.fromkeys(str(p) for p in prefixes if (p / "drive_c").is_dir()))

    launcher_dirs = [str(layout.home / rel) for rel in LAUNCHER_DIRS if (layout.home / rel).is_dir()] if shortcut else []

    return GameContext(
        app_id=app_id,
        name=name,
        kind="non-steam" if shortcut else "steam",
        executable=exe,
        start_dir=start_dir,
        launch_options=options,
        compat_tool=details.get("compat_tool", ""),
        install_dir=str(install) if install is not None and install.is_dir() else "",
        prefixes=unique_prefixes,
        steam_cloud_dirs=[str(p) for p in layout.userdata_dirs_for(app_id)],
        launcher_dirs=launcher_dirs,
    )


def from_dict(raw: dict[str, object]) -> GameContext:
    known = {name for name in GameContext.__dataclass_fields__}
    values = {key: value for key, value in raw.items() if key in known}
    return GameContext(**values)  # type: ignore[arg-type]  # shape written by to_dict
