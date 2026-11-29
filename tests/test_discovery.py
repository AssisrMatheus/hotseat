from __future__ import annotations

import os
from unittest import mock

from hotseat import discovery
from hotseat.errors import DiscoveryError
from hotseat.state import new_candidate

from . import fake_agents
from .fixtures import APP_ID, SHORTCUT_ID, MachineTestCase


class DiscoveryTests(MachineTestCase):
    def setUp(self) -> None:
        super().setUp()
        self._env = mock.patch.dict(os.environ, {"PATH": "/usr/bin:/bin"})
        self._env.start()
        self.bin = self.machine.home / ".local" / "bin"

    def tearDown(self) -> None:
        self._env.stop()
        super().tearDown()

    def test_agent_output_only_produces_candidates(self) -> None:
        """Invariant S7: an agent's answer becomes candidates; nothing is managed or written."""
        def entry(path: object) -> dict[str, str]:
            return {"path": str(path), "kind": "saves", "confidence": "high", "reason": "r", "source_url": ""}

        reply = {"game": "Hollow Lands", "notes": "Cloud saves exist too.", "paths": [
            entry(self.machine.shortcut_save_root),
            entry(self.machine.shortcut_user / "AppData"),   # too broad
            entry("/etc"),                                    # outside allowed places
            entry(self.machine.home / "missing"),             # doesn't exist
        ]}  # fmt: skip
        fake_agents.install(self.bin, "claude", fake_agents.CLAUDE, reply)
        self.engine.track_game(SHORTCUT_ID, self.machine.shortcut_details())  # type: ignore[arg-type]
        result = self.engine.discover(SHORTCUT_ID, "agent")
        self.assertEqual(result["added"], 1)
        self.assertEqual(result["notes"], "Cloud saves exist too.")
        game = self.engine.overview()["games"][SHORTCUT_ID]  # type: ignore[index]
        self.assertEqual([c["path"] for c in game["candidates"]], [str(self.machine.shortcut_save_root)])
        self.assertEqual(game["candidates"][0]["confidence"], "high")
        self.assertEqual(game["roots"], [])
        self.assertFalse(game["managed"])

    def test_a_new_answer_refreshes_a_folder_that_was_already_a_candidate(self) -> None:
        """An older search left the game folder as a candidate without patterns; the next answer's
        patterns must reach it, not be dropped as a duplicate."""
        install = self.machine.shortcut_install
        entry = {"path": str(install), "include": [], "kind": "saves", "confidence": "medium",
                 "reason": "old", "source_url": ""}  # fmt: skip
        self.engine.track_game(SHORTCUT_ID, self.machine.shortcut_details())  # type: ignore[arg-type]
        with self.engine.store.transaction() as state:
            state["games"][SHORTCUT_ID]["candidates"] = [new_candidate(str(install), "agent:claude", "old")]
        newer = {**entry, "include": ["*.usr"], "confidence": "high", "reason": "new"}
        fake_agents.install(self.bin, "claude", fake_agents.CLAUDE, {"game": "H", "notes": "", "paths": [newer]})
        result = self.engine.discover(SHORTCUT_ID, "agent")
        game = self.engine.overview()["games"][SHORTCUT_ID]  # type: ignore[index]
        self.assertEqual(len(game["candidates"]), 1)
        self.assertEqual(game["candidates"][0]["include"], ["*.usr"])
        self.assertEqual(game["candidates"][0]["confidence"], "high")
        self.assertEqual(result["added"], 0)

    def test_a_game_folder_without_patterns_is_never_offered(self) -> None:
        """Invariant S8: it could never be confirmed, so it isn't a candidate at all."""
        entry = {"path": str(self.machine.shortcut_install), "include": [], "kind": "saves",
                 "confidence": "high", "reason": "r", "source_url": ""}  # fmt: skip
        fake_agents.install(self.bin, "claude", fake_agents.CLAUDE, {"game": "H", "notes": "", "paths": [entry]})
        self.engine.track_game(SHORTCUT_ID, self.machine.shortcut_details())  # type: ignore[arg-type]
        self.engine.discover(SHORTCUT_ID, "agent")
        self.assertEqual(self.engine.overview()["games"][SHORTCUT_ID]["candidates"], [])  # type: ignore[index]

    def test_an_old_game_folder_candidate_without_patterns_is_forgotten(self) -> None:
        install = self.machine.shortcut_install
        self.engine.track_game(SHORTCUT_ID, self.machine.shortcut_details())  # type: ignore[arg-type]
        with self.engine.store.transaction() as state:
            state["games"][SHORTCUT_ID]["candidates"] = [new_candidate(str(install), "agent:claude", "old")]
        fake_agents.install(self.bin, "claude", fake_agents.CLAUDE, {"game": "H", "notes": "", "paths": []})
        self.engine.discover(SHORTCUT_ID, "agent")
        self.assertEqual(self.engine.overview()["games"][SHORTCUT_ID]["candidates"], [])  # type: ignore[index]

    def test_session_files_in_the_game_folder_become_patterns(self) -> None:
        install = self.machine.shortcut_install
        self.engine.track_game(SHORTCUT_ID, self.machine.shortcut_details())  # type: ignore[arg-type]
        context = self.engine._context(SHORTCUT_ID, self.engine.store.read()["games"][SHORTCUT_ID])  # noqa: SLF001
        found = discovery._folder_candidates(  # noqa: SLF001 -- the grouping under test
            [str(install / "PLAYER.USR"), str(self.machine.shortcut_save_root / "slot0.sav")],
            "session", "n", "medium", context, self.engine.layout,
        )  # fmt: skip
        include = {c["path"]: c["include"] for c in found}
        self.assertEqual(include[str(install)], ["/PLAYER.USR"])
        self.assertEqual(include[str(self.machine.shortcut_save_root)], [])

    def test_agent_patterns_for_a_game_folder_reach_the_candidate(self) -> None:
        install = self.machine.shortcut_install
        reply = {"game": "Hollow Lands", "notes": "", "paths": [
            {"path": str(install), "include": ["*.usr", "Saves/"], "kind": "saves", "confidence": "high",
             "reason": "r", "source_url": ""},
            {"path": str(self.machine.shortcut_save_root), "include": ["../escape"], "kind": "saves",
             "confidence": "high", "reason": "r", "source_url": ""},
        ]}  # fmt: skip
        fake_agents.install(self.bin, "claude", fake_agents.CLAUDE, reply)
        self.engine.track_game(SHORTCUT_ID, self.machine.shortcut_details())  # type: ignore[arg-type]
        self.engine.discover(SHORTCUT_ID, "agent")
        game = self.engine.overview()["games"][SHORTCUT_ID]  # type: ignore[index]
        include = {c["path"]: c["include"] for c in game["candidates"]}
        self.assertEqual(include[str(install)], ["*.usr", "Saves/"])
        # A pattern that could reach outside the folder is dropped; the folder stays a candidate.
        self.assertEqual(include[str(self.machine.shortcut_save_root)], [])

    def test_first_launch_asks_the_agent_first_for_a_non_steam_game(self) -> None:
        reply = {"game": "Hollow Lands", "notes": "", "paths": [{"path": str(self.machine.shortcut_save_root),
                 "kind": "saves", "confidence": "high", "reason": "r", "source_url": ""}]}  # fmt: skip
        fake_agents.install(self.bin, "claude", fake_agents.CLAUDE, reply)
        self.engine.track_game(SHORTCUT_ID, self.machine.shortcut_details())  # type: ignore[arg-type]
        with mock.patch.object(discovery, "ludusavi_command", return_value=["ludusavi"]), \
                mock.patch.object(discovery, "discover_ludusavi", return_value=[]) as ludusavi:  # fmt: skip
            result = self.engine.find_saves(SHORTCUT_ID)
        self.assertEqual(result["tried"], ["agent"])
        ludusavi.assert_not_called()
        self.assertEqual(len(result["candidates"]), 1)  # type: ignore[arg-type]

    def test_setup_stays_new_until_the_game_is_set_up_or_ignored(self) -> None:
        self.engine.track_game(SHORTCUT_ID, self.machine.shortcut_details())  # type: ignore[arg-type]
        self.assertEqual(self.engine.overview()["games"][SHORTCUT_ID]["setup"], "new")  # type: ignore[index]
        self.engine.track_game(SHORTCUT_ID, self.machine.shortcut_details())  # type: ignore[arg-type]
        self.assertEqual(self.engine.overview()["games"][SHORTCUT_ID]["setup"], "new")  # type: ignore[index]
        self.engine.finish_setup(SHORTCUT_ID, "ignored")
        self.engine.track_game(SHORTCUT_ID, self.machine.shortcut_details())  # type: ignore[arg-type]
        self.assertEqual(self.engine.overview()["games"][SHORTCUT_ID]["setup"], "ignored")  # type: ignore[index]

    def test_finish_setup_only_records_ignored(self) -> None:
        with self.assertRaises(DiscoveryError):
            self.engine.finish_setup(SHORTCUT_ID, "skipped")

    def test_a_game_skipped_by_an_older_version_is_asked_again(self) -> None:
        self.engine.track_game(SHORTCUT_ID, self.machine.shortcut_details())  # type: ignore[arg-type]
        with self.engine.store.transaction() as state:
            state["games"][SHORTCUT_ID]["setup"] = "skipped"
        self.assertEqual(self.engine.overview()["games"][SHORTCUT_ID]["setup"], "new")  # type: ignore[index]

    def test_a_non_steam_game_can_be_managed_and_swapped(self) -> None:
        self.engine.track_game(SHORTCUT_ID, self.machine.shortcut_details())  # type: ignore[arg-type]
        dad = str(self.engine.overview()["active_profile"])
        kid = self.engine.add_profile("Kid")["profile"]["id"]  # type: ignore[index]
        self.engine.confirm_roots(SHORTCUT_ID, [str(self.machine.shortcut_save_root)], dad)
        self.engine.prepare_launch(SHORTCUT_ID, kid)
        self.assertFalse((self.machine.shortcut_save_root / "slot0.sav").exists())
        self.engine.prepare_launch(SHORTCUT_ID, dad)
        self.assertEqual(self.read(self.machine.shortcut_save_root / "slot0.sav"), "hollow progress")

    def test_session_diff_proposes_the_folders_the_game_wrote_to(self) -> None:
        self.machine.write_save("old.sav", "before")
        self.engine.discover(APP_ID, "session")
        self.machine.write_save("slots/slot1.sav", "new")
        self.machine.write_save("D3DSCache/x.bin", "noise", root=self.machine.prefix_user / "AppData" / "Local")
        result = self.engine.session_ended(APP_ID)
        self.assertEqual(result["candidates"], 1)
        game = self.engine.overview()["games"][APP_ID]  # type: ignore[index]
        self.assertEqual([c["path"] for c in game["candidates"]], [str(self.machine.save_root / "slots")])

    def test_missing_ludusavi_is_reported_not_crashed(self) -> None:
        with mock.patch.object(discovery, "ludusavi_command", return_value=None), self.assertRaises(DiscoveryError):
            self.engine.discover(APP_ID, "ludusavi")

    def test_ludusavi_looks_up_a_non_steam_game_by_title(self) -> None:
        self.engine.track_game(SHORTCUT_ID, self.machine.shortcut_details())  # type: ignore[arg-type]
        with mock.patch.object(discovery, "ludusavi_command", return_value=["ludusavi"]), \
                mock.patch.object(discovery, "_run_json", return_value={}) as run:  # fmt: skip
            self.engine.discover(SHORTCUT_ID, "ludusavi")
        self.assertEqual(run.call_args_list[0].args[0][-2:], ["--normalized", "Hollow Lands"])
