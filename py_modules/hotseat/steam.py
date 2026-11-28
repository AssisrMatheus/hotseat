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

    def installed_app_name(self, app_id: str) -> str | None:
        """The game's name from its appmanifest, if it's installed in any library."""
        for library in self.libraries:
            manifest = library / "steamapps" / f"appmanifest_{app_id}.acf"
            if manifest.is_file():
                parsed = vdf.loads(manifest.read_text(encoding="utf-8", errors="replace"))
                state = parsed.get("appstate")
                if isinstance(state, dict):
                    name = state.get("name")
                    if isinstance(name, str):
                        return name
        return None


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
