from __future__ import annotations

from hotseat.errors import InvalidProfileError, InvalidRootError
from hotseat.state import Candidate

from .fixtures import APP_ID, GAME_NAME, MachineTestCase


class EngineTests(MachineTestCase):
    def test_candidates_are_never_swapped_until_confirmed(self) -> None:
        """Invariant S3."""
        self.machine.write_save("slot1.sav", "dad's progress")
        kid = self.engine.add_profile("Kid")["profile"]["id"]  # type: ignore[index]
        self.engine.track_game(APP_ID, GAME_NAME)
        with self.engine.store.transaction() as state:
            state["games"][APP_ID]["candidates"].append(
                Candidate(path=str(self.machine.save_root), source="agent:claude", note="")
            )
        result = self.engine.prepare_launch(APP_ID, kid)
        self.assertEqual(result, {"ok": True, "managed": False, "swapped": False})
        self.assertEqual(self.read(self.machine.save_root / "slot1.sav"), "dad's progress")

    def test_session_snapshot_goes_to_the_on_disk_owner(self) -> None:
        """Invariant S6: whoever is selected in the UI, progress belongs to the files' owner."""
        self.machine.write_save("slot1.sav", "dad v1")
        dad, kid = self.manage_with_two_profiles()
        self.engine.set_active_profile(kid)  # selected, but the game was launched without the picker
        self.machine.write_save("slot1.sav", "dad v2")
        self.engine.session_ended(APP_ID)
        dad_history = self.engine.history(APP_ID, dad)["points"]
        kid_history = self.engine.history(APP_ID, kid)["points"]
        self.assertEqual(len(dad_history), 2)  # type: ignore[arg-type]
        self.assertEqual(kid_history, [])

    def test_a_profile_whose_saves_are_on_disk_cannot_be_removed(self) -> None:
        self.machine.write_save("slot1.sav", "dad's progress")
        dad, _ = self.manage_with_two_profiles()
        with self.assertRaises(InvalidProfileError):
            self.engine.remove_profile(dad)

    def test_shared_folders_are_rejected_as_roots(self) -> None:
        dad = self.engine.overview()["active_profile"]
        for broad in (
            self.machine.prefix_user / "AppData" / "Roaming",
            self.machine.prefix_user,
            self.machine.home / ".config",
            self.machine.home,
        ):
            with self.subTest(path=broad), self.assertRaises(InvalidRootError):
                self.engine.confirm_roots(APP_ID, [str(broad)], dad)  # type: ignore[arg-type]

    def test_nested_roots_are_rejected(self) -> None:
        dad = self.engine.overview()["active_profile"]
        with self.assertRaises(InvalidRootError):
            self.engine.confirm_roots(
                APP_ID, [str(self.machine.save_root), str(self.machine.save_root / "slots")], dad  # type: ignore[arg-type]
            )

    def test_unchanged_saves_do_not_create_restore_points(self) -> None:
        self.machine.write_save("slot1.sav", "dad's progress")
        dad, _ = self.manage_with_two_profiles()
        self.engine.session_ended(APP_ID)
        self.engine.session_ended(APP_ID)
        self.assertEqual(len(self.engine.history(APP_ID, dad)["points"]), 1)  # type: ignore[arg-type]

    def test_game_name_comes_from_the_app_manifest(self) -> None:
        self.machine.write_save("slot1.sav", "x")
        self.manage_with_two_profiles()
        self.assertEqual(self.engine.overview()["games"][APP_ID]["name"], GAME_NAME)  # type: ignore[index]

    def test_widening_a_candidate_merges_it_with_its_siblings(self) -> None:
        self.engine.track_game(APP_ID, GAME_NAME)
        with self.engine.store.transaction() as state:
            state["games"][APP_ID]["candidates"] += [
                Candidate(path=str(self.machine.save_root / "slots"), source="session", note=""),
                Candidate(path=str(self.machine.save_root / "config"), source="session", note=""),
            ]
        self.engine.widen_candidate(APP_ID, str(self.machine.save_root / "slots"))
        game = self.engine.overview()["games"][APP_ID]  # type: ignore[index]
        self.assertEqual([c["path"] for c in game["candidates"]], [str(self.machine.save_root)])

    def test_widening_never_reaches_a_shared_folder(self) -> None:
        with self.assertRaises(InvalidRootError):
            self.engine.widen_candidate(APP_ID, str(self.machine.save_root))
