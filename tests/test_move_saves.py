from __future__ import annotations

from subprocess import CompletedProcess
from unittest import mock

from hotseat.errors import (
    GameNotManagedError,
    GameRunningError,
    InvalidProfileError,
    NoSavesError,
    ProfileNotFoundError,
    SwapFailedError,
    VaultError,
)
from hotseat.vault import Vault, root_key

from .fixtures import APP_ID, MachineTestCase


class MoveSavesTests(MachineTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.slot = self.machine.write_save("slots/one.sav", "source")
        self.source, self.target = self.manage_with_two_profiles()

    def stored(self, profile: str) -> str:
        folder = self.engine.vault.profile_dir(APP_ID, profile)
        return self.read(folder / root_key(str(self.machine.save_root)) / "slots/one.sav")

    def test_live_source_becomes_targets_and_future_sessions_stay_separate(self) -> None:
        self.slot.write_text("latest", encoding="utf-8")
        self.engine.move_saves(APP_ID, self.source, self.target)
        state = self.engine.store.read()
        self.assertEqual(state["games"][APP_ID]["on_disk"], self.target)
        self.assertEqual(state["active_profile"], self.source)
        self.assertEqual(self.stored(self.target), "latest")
        self.assertEqual(self.read(self.slot), "latest")
        self.slot.write_text("next session", encoding="utf-8")
        self.engine.session_ended(APP_ID)
        self.engine.prepare_launch(APP_ID, self.source)
        self.assertFalse(self.slot.exists())
        self.engine.prepare_launch(APP_ID, self.target)
        self.assertEqual(self.read(self.slot), "next session")
        before = self.engine.vault.history(APP_ID, self.source, 2)[1]
        self.engine.restore(APP_ID, self.source, before.commit)
        self.assertEqual(self.stored(self.source), "latest")
        self.assertEqual(self.read(self.slot), "next session")

    def test_live_destination_is_backed_up_and_replaced_without_merging(self) -> None:
        self.engine.prepare_launch(APP_ID, self.target)
        self.machine.write_save("slots/one.sav", "target")
        extra = self.machine.write_save("target-only.cfg", "settings")
        self.engine.move_saves(APP_ID, self.source, self.target)
        self.assertEqual(self.read(self.slot), "source")
        self.assertFalse(extra.exists())
        held = self.engine.data_dir / "quarantine" / APP_ID
        self.assertEqual([self.read(path) for path in held.rglob(extra.name)], ["settings"])
        moved, previous = self.engine.vault.history(APP_ID, self.target, 2)
        self.engine.restore(APP_ID, self.target, previous.commit)
        self.assertEqual(self.read(self.slot), "target")
        self.assertEqual(self.read(extra), "settings")
        self.engine.restore(APP_ID, self.target, moved.commit)
        self.assertFalse(extra.exists())
        self.assertEqual(self.read(self.slot), "source")
        self.engine.prepare_launch(APP_ID, self.source)
        self.assertFalse(self.slot.exists())

    def test_third_players_live_session_is_untouched_and_offline_target_can_roll_back(self) -> None:
        self.engine.add_profile("Guest")
        self.engine.prepare_launch(APP_ID, self.target)
        self.machine.write_save("slots/one.sav", "target")
        self.engine.prepare_launch(APP_ID, "guest")
        self.machine.write_save("slots/one.sav", "guest")
        before = self.engine.vault.history(APP_ID, self.target, 1)[0]
        self.engine.move_saves(APP_ID, self.source, self.target)
        self.assertEqual(self.read(self.slot), "guest")
        self.assertEqual(self.engine.store.read()["games"][APP_ID]["on_disk"], "guest")
        self.engine.prepare_launch(APP_ID, self.target)
        self.assertEqual(self.read(self.slot), "source")
        self.engine.restore(APP_ID, self.target, before.commit)
        self.assertEqual(self.read(self.slot), "target")
        self.engine.prepare_launch(APP_ID, "guest")
        self.assertEqual(self.read(self.slot), "guest")

    def test_all_roots_move_together_and_only_matching_files_move_in_filtered_roots(self) -> None:
        folder = self.machine.cloud_root
        selected = self.machine.write_save("sub/slot.SAV", "cloud", folder)
        other = self.machine.write_save("shared.dat", "unmanaged", folder)
        original = other.stat()
        self.engine.confirm_roots(
            APP_ID, [str(self.machine.save_root), str(folder)], self.source, {str(folder): ["*.sav"]}
        )
        self.engine.prepare_launch(APP_ID, self.target)
        extra = self.machine.write_save("old.sav", "target", folder)
        self.engine.move_saves(APP_ID, self.source, self.target)
        self.assertFalse(extra.exists())
        self.assertEqual(self.read(selected), "cloud")
        self.assertEqual(self.read(self.slot), "source")
        self.assertEqual(other.stat().st_ino, original.st_ino)
        self.assertEqual(list(self.engine.vault.path.rglob(other.name)), [])
        self.engine.prepare_launch(APP_ID, self.source)
        self.assertFalse(self.slot.exists())
        self.assertFalse(selected.exists())
        self.assertEqual(self.read(other), "unmanaged")

    def test_invalid_moves_cannot_overwrite_saves(self) -> None:
        with self.assertRaises(GameNotManagedError):
            self.engine.move_saves("999", self.source, self.target)
        with self.assertRaises(InvalidProfileError):
            self.engine.move_saves(APP_ID, self.source, self.source)
        with self.assertRaises(ProfileNotFoundError):
            self.engine.move_saves(APP_ID, self.source, "missing")
        with self.assertRaises(NoSavesError):
            self.engine.move_saves(APP_ID, self.target, self.source)
        self.machine.running.add(APP_ID)
        with self.assertRaises(GameRunningError):
            self.engine.move_saves(APP_ID, self.source, self.target)
        self.assertEqual(self.read(self.slot), "source")
        self.assertEqual(self.stored(self.source), "source")

    def test_repeating_a_move_from_an_empty_profile_cannot_erase_the_target(self) -> None:
        self.engine.move_saves(APP_ID, self.source, self.target)
        with self.assertRaises(NoSavesError):
            self.engine.move_saves(APP_ID, self.source, self.target)
        self.assertEqual(self.stored(self.target), "source")
        self.assertEqual(self.read(self.slot), "source")

    def test_destination_backup_contains_even_files_ignored_by_git(self) -> None:
        self.engine.prepare_launch(APP_ID, self.target)
        self.machine.write_save(".gitignore", "*.sav")
        self.machine.write_save("slots/one.sav", "target")
        self.engine.move_saves(APP_ID, self.source, self.target)
        before = self.engine.vault.history(APP_ID, self.target, 2)[1]
        self.engine.restore(APP_ID, self.target, before.commit)
        self.assertEqual(self.read(self.slot), "target")

    def test_the_latest_offline_destination_survives_a_live_source_handoff(self) -> None:
        self.engine.prepare_launch(APP_ID, self.target)
        self.machine.write_save("slots/one.sav", "old target")
        self.engine.prepare_launch(APP_ID, self.source)
        self.slot.write_text("latest source", encoding="utf-8")
        self.engine.move_saves(APP_ID, self.source, self.target)
        self.assertEqual(self.stored(self.target), "latest source")
        before = self.engine.vault.history(APP_ID, self.target, 2)[1]
        self.engine.restore(APP_ID, self.target, before.commit)
        self.assertEqual(self.read(self.slot), "old target")

    def test_a_failed_vault_copy_cannot_clear_either_profile(self) -> None:
        self.engine.add_profile("Guest")
        self.engine.prepare_launch(APP_ID, self.target)
        self.machine.write_save("slots/one.sav", "target")
        self.engine.prepare_launch(APP_ID, "guest")
        head = self.engine.vault.head()
        with mock.patch("hotseat.vault.copy_selected", return_value=None):
            with self.assertRaises(VaultError):
                self.engine.move_saves(APP_ID, self.source, self.target)
        self.assertEqual(self.engine.vault.head(), head)
        self.assertEqual(self.stored(self.source), "source")
        self.assertEqual(self.stored(self.target), "target")

    def test_failed_ownership_change_restores_both_vault_profiles(self) -> None:
        with mock.patch.object(self.engine.store, "write", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.engine.move_saves(APP_ID, self.source, self.target)
        self.assertEqual(self.engine.store.read()["games"][APP_ID]["on_disk"], self.source)
        self.assertEqual(self.stored(self.source), "source")
        self.assertFalse(self.engine.vault.has_profile_data(APP_ID, self.target))
        self.engine.prepare_launch(APP_ID, self.target)
        self.assertFalse(self.slot.exists())

    def test_late_writes_to_the_live_target_are_never_overwritten(self) -> None:
        self.engine.prepare_launch(APP_ID, self.target)
        self.machine.write_save("slots/one.sav", "target")

        def running_check(app_id: str) -> bool:
            if self.stored(self.target) == "source":
                self.slot.write_text("late change", encoding="utf-8")
            return False

        self.engine.snapshot_now(APP_ID)
        self.engine.is_running = running_check
        with self.assertRaises(VaultError):
            self.engine.move_saves(APP_ID, self.source, self.target)
        self.assertEqual(self.read(self.slot), "late change")
        self.assertEqual(self.stored(self.source), "source")
        self.assertEqual(self.stored(self.target), "target")

    def test_quarantine_cleanup_failure_does_not_reverse_a_verified_move(self) -> None:
        self.engine.prepare_launch(APP_ID, self.target)
        self.machine.write_save("slots/one.sav", "target")
        with mock.patch("hotseat.swap.prune_quarantine", side_effect=OSError("busy")):
            with self.assertLogs("hotseat", level="WARNING"):
                self.engine.move_saves(APP_ID, self.source, self.target)
        self.assertEqual(self.read(self.slot), "source")
        self.assertEqual(self.stored(self.target), "source")
        self.engine.prepare_launch(APP_ID, self.source)
        self.assertFalse(self.slot.exists())

    def test_failed_live_swap_leaves_both_profiles_playable(self) -> None:
        self.engine.prepare_launch(APP_ID, self.target)
        self.machine.write_save("slots/one.sav", "target")
        with mock.patch("hotseat.swap.copy_selected", side_effect=OSError("disk full")):
            with self.assertRaises(SwapFailedError):
                self.engine.move_saves(APP_ID, self.source, self.target)
        self.assertEqual(self.read(self.slot), "target")
        self.assertEqual(self.stored(self.source), "source")
        self.assertEqual(self.stored(self.target), "target")
        self.engine.prepare_launch(APP_ID, self.source)
        self.assertEqual(self.read(self.slot), "source")

    def test_failed_commit_leaves_the_live_owner_and_both_vault_copies_intact(self) -> None:
        self.engine.prepare_launch(APP_ID, self.target)
        self.machine.write_save("slots/one.sav", "target")
        self.engine.snapshot_now(APP_ID)
        original = Vault._git

        def fail_commit(vault: Vault, *args: str, check: bool = True) -> CompletedProcess[str]:
            if args[0] == "commit":
                raise VaultError("disk full")
            return original(vault, *args, check=check)

        with mock.patch.object(Vault, "_git", fail_commit):
            with self.assertRaises(VaultError):
                self.engine.move_saves(APP_ID, self.source, self.target)
        self.assertEqual(self.read(self.slot), "target")
        self.assertEqual(self.stored(self.source), "source")
        self.assertEqual(self.stored(self.target), "target")
        self.assertTrue(self.engine.vault.is_clean(APP_ID, self.source))
        self.assertTrue(self.engine.vault.is_clean(APP_ID, self.target))
