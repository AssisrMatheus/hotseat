"""A fake machine: a home folder with a Steam install, a Proton prefix and Steam Cloud folders.

Nothing on the real host is read. Tests build one per case in a temporary folder.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from hotseat.engine import Engine
from hotseat.steam import detect

APP_ID = "4242"
GAME_NAME = "Test Quest"
# A non-Steam shortcut: a Heroic-installed game with its own prefix under ~/Games/Heroic.
SHORTCUT_ID = "3123456789"
SHORTCUT_NAME = "Hollow Lands"


class FakeMachine:
    def __init__(self, root: Path) -> None:
        self.home = root / "home"
        self.steam = self.home / ".local" / "share" / "Steam"
        self.running: set[str] = set()
        steamapps = self.steam / "steamapps"
        steamapps.mkdir(parents=True)
        (steamapps / "libraryfolders.vdf").write_text(
            f'"libraryfolders"\n{{\n  "0"\n  {{\n    "path" "{self.steam}"\n  }}\n}}\n', encoding="utf-8"
        )
        (steamapps / f"appmanifest_{APP_ID}.acf").write_text(
            f'"AppState"\n{{\n  "appid" "{APP_ID}"\n  "name" "{GAME_NAME}"\n}}\n', encoding="utf-8"
        )
        self.prefix_user = steamapps / "compatdata" / APP_ID / "pfx" / "drive_c" / "users" / "steamuser"
        self.save_root = self.prefix_user / "AppData" / "Roaming" / "TestQuest"
        self.save_root.mkdir(parents=True)
        self.cloud_root = self.steam / "userdata" / "12345" / APP_ID / "remote"
        self.cloud_root.mkdir(parents=True)

        heroic = self.home / "Games" / "Heroic"
        self.shortcut_install = heroic / "HollowLands"
        self.shortcut_install.mkdir(parents=True)
        (self.shortcut_install / "Hollow.exe").write_text("MZ", encoding="utf-8")
        self.shortcut_prefix = heroic / "Prefixes" / "default" / "Hollow Lands"
        self.shortcut_user = self.shortcut_prefix / "drive_c" / "users" / "steamuser"
        self.shortcut_save_root = self.shortcut_user / "AppData" / "LocalLow" / "Moth" / "HollowLands"
        self.shortcut_save_root.mkdir(parents=True)
        (self.shortcut_save_root / "slot0.sav").write_text("hollow progress", encoding="utf-8")

    def shortcut_details(self) -> dict[str, str]:
        return {
            "name": SHORTCUT_NAME,
            "exe": f'"{self.shortcut_install / "Hollow.exe"}"',
            "start_dir": f'"{self.shortcut_install}"',
            "launch_options": f'WINEPREFIX="{self.shortcut_prefix}" %command%',
            "compat_tool": "proton_9",
        }

    def write_save(self, relative: str, content: str, root: Path | None = None) -> Path:
        path = (root or self.save_root) / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def engine(self) -> Engine:
        return Engine(
            home=self.home,
            data_dir=self.home / ".local" / "share" / "hotseat",
            layout=detect(self.home),
            is_running=lambda app_id: app_id in self.running,
        )


class MachineTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="hotseat-test-")
        self.machine = FakeMachine(Path(self._tmp.name))
        self.engine = self.machine.engine()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def read(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")

    def manage_with_two_profiles(self) -> tuple[str, str]:
        """Player 1 owns the current save; a second profile, Kid, has none yet."""
        first = self.engine.overview()["active_profile"]
        assert isinstance(first, str)
        kid = self.engine.add_profile("Kid")["profile"]
        assert isinstance(kid, dict)
        self.engine.confirm_roots(APP_ID, [str(self.machine.save_root)], first)
        return first, kid["id"]
