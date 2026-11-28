from __future__ import annotations

from unittest import mock

from hotseat.errors import GameRunningError, SwapFailedError, VaultError

from .fixtures import APP_ID, MachineTestCase


class SwapTests(MachineTestCase):
    def test_each_profile_gets_back_exactly_its_own_save(self) -> None:
        self.machine.write_save("slot1.sav", "dad's progress")
        dad, kid = self.manage_with_two_profiles()

        self.engine.prepare_launch(APP_ID, kid)
        self.assertFalse((self.machine.save_root / "slot1.sav").exists(), "a new profile starts with no save")
        self.machine.write_save("slot1.sav", "kid's progress")
        self.engine.session_ended(APP_ID)

        self.engine.prepare_launch(APP_ID, dad)
        self.assertEqual(self.read(self.machine.save_root / "slot1.sav"), "dad's progress")

        self.engine.prepare_launch(APP_ID, kid)
        self.assertEqual(self.read(self.machine.save_root / "slot1.sav"), "kid's progress")

    def test_progress_made_outside_hotseat_is_backed_up_before_a_swap(self) -> None:
        self.machine.write_save("slot1.sav", "v1")
        dad, kid = self.manage_with_two_profiles()
        # Dad keeps playing without the plugin noticing the session end.
        self.machine.write_save("slot1.sav", "v2")
        self.engine.prepare_launch(APP_ID, kid)
        self.engine.prepare_launch(APP_ID, dad)
        self.assertEqual(self.read(self.machine.save_root / "slot1.sav"), "v2")

    def test_swap_never_removes_live_files_before_verified_commit(self) -> None:
        """Invariant S1."""
        self.machine.write_save("slot1.sav", "dad's progress")
        _, kid = self.manage_with_two_profiles()
        self.machine.write_save("slot1.sav", "unsaved-to-vault progress")
        with mock.patch.object(self.engine.vault, "store", side_effect=VaultError("disk full")):
            with self.assertRaises(VaultError):
                self.engine.prepare_launch(APP_ID, kid)
        self.assertEqual(self.read(self.machine.save_root / "slot1.sav"), "unsaved-to-vault progress")
        self.assertNotEqual(self.engine.overview()["games"][APP_ID]["on_disk"], kid)  # type: ignore[index]

    def test_swap_refuses_while_game_running(self) -> None:
        """Invariant S2."""
        self.machine.write_save("slot1.sav", "dad's progress")
        _, kid = self.manage_with_two_profiles()
        self.machine.running.add(APP_ID)
        with self.assertRaises(GameRunningError):
            self.engine.prepare_launch(APP_ID, kid)
        self.assertEqual(self.read(self.machine.save_root / "slot1.sav"), "dad's progress")

    def test_failed_swap_restores_previous_live_files(self) -> None:
        """Invariant S4."""
        self.machine.write_save("slot1.sav", "dad's progress")
        self.machine.write_save("profile.cfg", "dad's settings")
        _, kid = self.manage_with_two_profiles()
        with mock.patch("hotseat.swap.copy_tree", side_effect=OSError("I/O error")):
            with self.assertRaises(SwapFailedError):
                self.engine.prepare_launch(APP_ID, kid)
        self.assertEqual(self.read(self.machine.save_root / "slot1.sav"), "dad's progress")
        self.assertEqual(self.read(self.machine.save_root / "profile.cfg"), "dad's settings")

    def test_replaced_live_files_are_kept_in_quarantine(self) -> None:
        """Invariant S4: the files a swap replaces stay recoverable outside the vault too."""
        self.machine.write_save("slot1.sav", "dad's progress")
        _, kid = self.manage_with_two_profiles()
        self.engine.prepare_launch(APP_ID, kid)
        quarantined = list((self.engine.data_dir / "quarantine" / APP_ID).rglob("slot1.sav"))
        self.assertEqual([self.read(path) for path in quarantined], ["dad's progress"])

    def test_files_outside_the_roots_are_never_touched(self) -> None:
        """Invariant S3."""
        neighbour = self.machine.write_save("other.sav", "another game", root=self.machine.save_root.parent / "OtherGame")
        self.machine.write_save("slot1.sav", "dad's progress")
        _, kid = self.manage_with_two_profiles()
        self.engine.prepare_launch(APP_ID, kid)
        self.assertEqual(self.read(neighbour), "another game")
