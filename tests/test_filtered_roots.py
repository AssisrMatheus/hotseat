"""A save root with file patterns: only the matching files are backed up and swapped.

The case that motivated it: a game that writes its save next to its executable, so the only
folder holding the save is the 14,000-file install folder.
"""

from __future__ import annotations

from pathlib import Path
from unittest import mock

from hotseat.errors import InvalidRootError, SwapFailedError

from .fixtures import SHORTCUT_ID, MachineTestCase

PATTERNS = ["*.usr", "Saves/"]


class FilteredRootTests(MachineTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.install = self.machine.shortcut_install
        self.engine.track_game(SHORTCUT_ID, self.machine.shortcut_details())  # type: ignore[arg-type]
        self.machine.write_save("Assets/level1.rez", "game data", root=self.install)
        self.machine.write_save("PLAYER.USR", "dad's progress", root=self.install)
        self.machine.write_save("Saves/slot1.sav", "dad's slot", root=self.install)
        self.dad = str(self.engine.overview()["active_profile"])
        self.kid = self.engine.add_profile("Kid")["profile"]["id"]  # type: ignore[index]

    def manage(self) -> None:
        root = str(self.install)
        self.engine.confirm_roots(SHORTCUT_ID, [root], self.dad, {root: PATTERNS})

    def vault_files(self, profile: str) -> set[str]:
        folder = self.engine.vault.profile_dir(SHORTCUT_ID, profile)
        return {p.relative_to(folder).as_posix().split("/", 1)[1] for p in folder.rglob("*") if p.is_file() and p.parent != folder}

    def test_the_game_folder_cannot_be_managed_whole(self) -> None:
        with self.assertRaises(InvalidRootError):
            self.engine.confirm_roots(SHORTCUT_ID, [str(self.install)], self.dad)

    def test_only_selected_files_reach_the_vault(self) -> None:
        self.manage()
        self.assertEqual(self.vault_files(self.dad), {"PLAYER.USR", "Saves/slot1.sav"})

    def test_a_swap_never_touches_files_outside_the_patterns(self) -> None:
        """Invariant S3, for a filtered root: the game's own files stay put."""
        self.manage()
        exe_before = (self.install / "Hollow.exe").stat()
        self.engine.prepare_launch(SHORTCUT_ID, self.kid)
        self.assertFalse((self.install / "PLAYER.USR").exists(), "a new profile starts with no save")
        self.assertFalse((self.install / "Saves" / "slot1.sav").exists())
        self.assertEqual(self.read(self.install / "Assets" / "level1.rez"), "game data")
        self.assertEqual((self.install / "Hollow.exe").stat().st_ino, exe_before.st_ino)

    def test_each_profile_gets_back_its_own_files(self) -> None:
        self.manage()
        self.engine.prepare_launch(SHORTCUT_ID, self.kid)
        self.machine.write_save("PLAYER.USR", "kid's progress", root=self.install)
        self.engine.session_ended(SHORTCUT_ID)
        self.engine.prepare_launch(SHORTCUT_ID, self.dad)
        self.assertEqual(self.read(self.install / "PLAYER.USR"), "dad's progress")
        self.assertEqual(self.read(self.install / "Saves" / "slot1.sav"), "dad's slot")
        self.engine.prepare_launch(SHORTCUT_ID, self.kid)
        self.assertEqual(self.read(self.install / "PLAYER.USR"), "kid's progress")
        self.assertEqual(self.read(self.install / "Assets" / "level1.rez"), "game data")

    def test_replaced_files_are_kept_in_quarantine(self) -> None:
        """Invariant S4, for a filtered root."""
        self.manage()
        self.engine.prepare_launch(SHORTCUT_ID, self.kid)
        held = list((self.engine.data_dir / "quarantine" / SHORTCUT_ID).rglob("PLAYER.USR"))
        self.assertEqual([self.read(path) for path in held], ["dad's progress"])
        self.assertEqual(list((self.engine.data_dir / "quarantine").rglob("level1.rez")), [])

    def test_a_failed_swap_puts_the_selected_files_back(self) -> None:
        """Invariant S4, for a filtered root: failure while copying the new profile in."""
        self.manage()
        with mock.patch("hotseat.swap.copy_selected", side_effect=OSError("I/O error")):
            with self.assertRaises(SwapFailedError):
                self.engine.prepare_launch(SHORTCUT_ID, self.kid)
        self.assertEqual(self.read(self.install / "PLAYER.USR"), "dad's progress")
        self.assertEqual(self.read(self.install / "Saves" / "slot1.sav"), "dad's slot")
        self.assertEqual(self.read(self.install / "Assets" / "level1.rez"), "game data")

    def test_a_swap_failing_mid_move_puts_the_moved_files_back(self) -> None:
        """Invariant S4: failure after some files already went to quarantine."""
        self.manage()
        real_move = __import__("hotseat.fsops", fromlist=["move_file"]).move_file
        calls: list[Path] = []

        def flaky(source: Path, destination: Path) -> None:
            calls.append(source)
            if len(calls) == 2:
                raise OSError("I/O error")
            real_move(source, destination)

        with mock.patch("hotseat.swap.move_file", side_effect=flaky):
            with self.assertRaises(SwapFailedError):
                self.engine.prepare_launch(SHORTCUT_ID, self.kid)
        self.assertEqual(self.read(self.install / "PLAYER.USR"), "dad's progress")
        self.assertEqual(self.read(self.install / "Saves" / "slot1.sav"), "dad's slot")

    def test_bad_patterns_are_refused_before_anything_is_saved(self) -> None:
        root = str(self.install)
        with self.assertRaises(InvalidRootError):
            self.engine.confirm_roots(SHORTCUT_ID, [root], self.dad, {root: ["../*"]})
        self.assertFalse(self.engine.overview()["games"][SHORTCUT_ID]["managed"])  # type: ignore[index]

    def test_a_whole_game_folder_is_never_backed_up(self) -> None:
        """Invariant S8: a root holding the game, confirmed before the check existed, is refused at
        backup time; the launch stops and nothing is copied or moved."""
        with self.engine.store.transaction() as state:
            game = state["games"][SHORTCUT_ID]
            game["roots"] = [str(self.install)]
            game["on_disk"] = self.dad
        with self.assertRaises(InvalidRootError):
            self.engine.prepare_launch(SHORTCUT_ID, self.kid)
        self.assertFalse(self.engine.vault.profile_dir(SHORTCUT_ID, self.dad).exists())
        self.assertEqual(self.read(self.install / "PLAYER.USR"), "dad's progress")
        self.assertEqual(self.read(self.install / "Assets" / "level1.rez"), "game data")
