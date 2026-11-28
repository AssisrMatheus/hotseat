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
