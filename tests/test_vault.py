from __future__ import annotations

import subprocess

from .fixtures import APP_ID, MachineTestCase


class VaultTests(MachineTestCase):
    def commit_count(self) -> int:
        out = subprocess.run(
            ["git", "-C", str(self.engine.vault.path), "rev-list", "--count", "HEAD"],
            capture_output=True, text=True, check=True,
        )  # fmt: skip
        return int(out.stdout)

    def test_restore_point_rollback_appends_a_commit(self) -> None:
        """Invariant S5."""
        self.machine.write_save("slot1.sav", "monday")
        dad, _ = self.manage_with_two_profiles()
        monday = self.engine.history(APP_ID, dad)["points"][0]["commit"]  # type: ignore[index]
        self.machine.write_save("slot1.sav", "tuesday")
        self.engine.session_ended(APP_ID)
        before = self.commit_count()

        self.engine.restore(APP_ID, dad, monday)

        self.assertEqual(self.read(self.machine.save_root / "slot1.sav"), "monday")
        self.assertGreater(self.commit_count(), before)
        messages = [p["message"] for p in self.engine.history(APP_ID, dad, limit=100)["points"]]  # type: ignore[union-attr]
        self.assertTrue(any("rolled back" in m for m in messages))
        self.assertIn(monday, [p["commit"] for p in self.engine.history(APP_ID, dad, limit=100)["points"]])  # type: ignore[union-attr]

    def test_rollback_of_a_profile_not_on_disk_leaves_live_files_alone(self) -> None:
        self.machine.write_save("slot1.sav", "dad's")
        dad, kid = self.manage_with_two_profiles()
        self.engine.prepare_launch(APP_ID, kid)
        self.machine.write_save("slot1.sav", "kid's")
        self.engine.session_ended(APP_ID)
        first = self.engine.history(APP_ID, dad, limit=100)["points"][-1]["commit"]  # type: ignore[index]
        self.engine.restore(APP_ID, dad, first)
        self.assertEqual(self.read(self.machine.save_root / "slot1.sav"), "kid's")

    def test_a_restore_point_from_another_profile_is_refused(self) -> None:
        from hotseat.errors import VaultError

        self.machine.write_save("slot1.sav", "dad's")
        dad, kid = self.manage_with_two_profiles()
        dad_point = self.engine.history(APP_ID, dad)["points"][0]["commit"]  # type: ignore[index]
        with self.assertRaises(VaultError):
            self.engine.restore(APP_ID, kid, dad_point)


class VaultLocationTests(MachineTestCase):
    """The vault can live in a synced folder (e.g. Syncthing), away from Hotseat's data folder."""

    def synced(self) -> "Path":
        from pathlib import Path

        return Path(self.machine.home / "Documents" / "synced" / "saves")

    def test_moving_the_vault_keeps_every_restore_point(self) -> None:
        self.machine.write_save("slot1.sav", "monday")
        dad, kid = self.manage_with_two_profiles()
        before = self.engine.history(APP_ID, dad)["points"]
        result = self.engine.set_vault_dir(str(self.synced()))
        self.assertTrue(result["moved"])
        self.assertTrue((self.synced() / ".git").is_dir())
        self.assertFalse((self.engine.data_dir / "vault").exists())
        self.assertEqual(self.engine.history(APP_ID, dad)["points"], before)
        # Swapping keeps working against the new place.
        self.engine.prepare_launch(APP_ID, kid)
        self.engine.prepare_launch(APP_ID, dad)
        self.assertEqual(self.read(self.machine.save_root / "slot1.sav"), "monday")
        self.assertTrue((self.synced() / APP_ID / dad).is_dir())

    def test_a_vault_set_before_any_game_is_used_from_the_first_backup(self) -> None:
        self.engine.set_vault_dir(str(self.synced()))
        self.machine.write_save("slot1.sav", "x")
        self.manage_with_two_profiles()
        self.assertTrue((self.synced() / ".git").is_dir())
        self.assertFalse((self.engine.data_dir / "vault").exists())

    def test_the_vault_never_moves_into_a_folder_with_other_files(self) -> None:
        from hotseat.errors import VaultError

        self.synced().mkdir(parents=True)
        (self.synced() / "notes.txt").write_text("mine", encoding="utf-8")
        with self.assertRaises(VaultError):
            self.engine.set_vault_dir(str(self.synced()))
        self.assertEqual(self.read(self.synced() / "notes.txt"), "mine")

    def test_a_save_folder_may_not_overlap_the_vault(self) -> None:
        """Invariant S3: a swap must never move Hotseat's own backups."""
        from hotseat.errors import InvalidRootError

        self.engine.set_vault_dir(str(self.synced()))
        dad = str(self.engine.overview()["active_profile"])
        for path in (self.synced() / "4242", self.synced().parent):
            with self.subTest(path=path), self.assertRaises(InvalidRootError):
                path.mkdir(parents=True, exist_ok=True)
                self.engine.confirm_roots(APP_ID, [str(path)], dad)

    def test_the_session_scan_ignores_a_vault_under_documents(self) -> None:
        self.engine.set_vault_dir(str(self.synced()))
        self.machine.write_save("slot1.sav", "x")
        self.manage_with_two_profiles()
        self.engine.discover(APP_ID, "session")
        self.machine.write_save("slot1.sav", "y")
        self.engine.session_ended(APP_ID)  # commits into the vault under ~/Documents
        game = self.engine.overview()["games"][APP_ID]  # type: ignore[index]
        self.assertFalse(any(str(self.synced()) in c["path"] for c in game["candidates"]))
