"""Where Steam keeps things on this machine: install roots, libraries, Proton prefixes, userdata.

Covers native Steam (SteamOS, Arch, CachyOS: `~/.local/share/Steam`, `~/.steam/steam`) and the
Flatpak build. Paths are resolved, so the `~/.steam/steam` symlink and the real folder count once.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import vdf

STEAM_ROOT_CANDIDATES = (
    ".local/share/Steam",
    ".steam/steam",
    ".steam/root",
    ".var/app/com.valvesoftware.Steam/.local/share/Steam",
    ".var/app/com.valvesoftware.Steam/data/Steam",
)


# Steam gives non-Steam shortcuts an app id with the top bit set, and launches them under a
# 64-bit game id: the app id in the high 32 bits, 0x02000000 in the low ones.
SHORTCUT_APP_ID_MIN = 2**31
SHORTCUT_GAME_ID_FLAG = 0x02000000


def is_shortcut(app_id: str) -> bool:
    return app_id.isdigit() and int(app_id) >= SHORTCUT_APP_ID_MIN


def shortcut_game_id(app_id: str) -> str:
    return str((int(app_id) << 32) | SHORTCUT_GAME_ID_FLAG)


def normalize_app_id(raw: str) -> str:
    """Accept a 32-bit app id (signed or unsigned) or a shortcut's 64-bit game id."""
    value = int(raw)
    if value < 0:
        value += 2**32
    if value > 0xFFFFFFFF:
        value >>= 32
    return str(value)


@dataclass(frozen=True)
class SteamLayout:
    home: Path
    roots: tuple[Path, ...]
    libraries: tuple[Path, ...]

    def prefix_for(self, app_id: str) -> Path | None:
        """The Proton prefix (the folder holding `drive_c`) for a game, if it has one."""
        for library in self.libraries:
            prefix = library / "steamapps" / "compatdata" / app_id / "pfx"
            if (prefix / "drive_c").is_dir():
                return prefix
        return None

    def userdata_dirs_for(self, app_id: str) -> list[Path]:
        """Steam Cloud's local folders for a game: `userdata/<account>/<app_id>`, per account."""
        found: list[Path] = []
        for root in self.roots:
            userdata = root / "userdata"
            if not userdata.is_dir():
                continue
            for account in sorted(userdata.iterdir()):
                candidate = account / app_id
                if account.name.isdigit() and candidate.is_dir():
                    found.append(candidate)
        return found

    def _manifest_field(self, app_id: str, field: str) -> tuple[Path, str] | None:
        for library in self.libraries:
            manifest = library / "steamapps" / f"appmanifest_{app_id}.acf"
            if manifest.is_file():
                parsed = vdf.loads(manifest.read_text(encoding="utf-8", errors="replace"))
                state = parsed.get("appstate")
                if isinstance(state, dict):
                    value = state.get(field)
                    if isinstance(value, str):
                        return library, value
        return None

    def installed_app_name(self, app_id: str) -> str | None:
        """The game's name from its appmanifest, if it's installed in any library."""
        found = self._manifest_field(app_id, "name")
        return found[1] if found else None

    def installed_app_ids(self) -> set[str]:
        found: set[str] = set()
        for library in self.libraries:
            for manifest in (library / "steamapps").glob("appmanifest_*.acf"):
                app_id = manifest.stem.removeprefix("appmanifest_")
                if app_id.isdigit():
                    found.add(app_id)
        return found

    def install_dir_for(self, app_id: str) -> Path | None:
        """`steamapps/common/<installdir>` for an installed Steam game."""
        found = self._manifest_field(app_id, "installdir")
        if found is None:
            return None
        path = found[0] / "steamapps" / "common" / found[1]
        return path if path.is_dir() else None


def _libraries(root: Path) -> list[Path]:
    libraries = [root]
    library_file = root / "steamapps" / "libraryfolders.vdf"
    if not library_file.is_file():
        return libraries
    parsed = vdf.loads(library_file.read_text(encoding="utf-8", errors="replace"))
    folders = parsed.get("libraryfolders")
    if not isinstance(folders, dict):
        return libraries
    for entry in folders.values():
        if isinstance(entry, dict):
            path = entry.get("path")
            if isinstance(path, str) and Path(path).is_dir():
                libraries.append(Path(path))
    return libraries


def detect(home: Path) -> SteamLayout:
    roots: list[Path] = []
    for relative in STEAM_ROOT_CANDIDATES:
        candidate = home / relative
        if candidate.is_dir():
            resolved = candidate.resolve()
            if resolved not in roots:
                roots.append(resolved)
    libraries: list[Path] = []
    for root in roots:
        for library in _libraries(root):
            resolved = library.resolve()
            if resolved not in libraries:
                libraries.append(resolved)
    return SteamLayout(home=home, roots=tuple(roots), libraries=tuple(libraries))
