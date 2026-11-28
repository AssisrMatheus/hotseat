from __future__ import annotations

import json
import os
from pathlib import Path
from unittest import mock

from hotseat import discovery

from .fixtures import APP_ID, MachineTestCase


class DiscoveryTests(MachineTestCase):
    def test_agent_output_only_produces_candidates(self) -> None:
        """Invariant S7: an agent's answer becomes candidates; nothing is managed or written."""
        bin_dir = self.machine.home / ".local" / "bin"
        bin_dir.mkdir(parents=True)
        answer = {"paths": [
            {"path": str(self.machine.save_root), "reason": "PCGamingWiki"},
            {"path": str(self.machine.prefix_user / "AppData"), "reason": "too broad"},
            {"path": "/etc", "reason": "outside home"},
            {"path": str(self.machine.home / "missing"), "reason": "doesn't exist"},
        ]}  # fmt: skip
        reply = bin_dir / "reply.json"
        reply.write_text(json.dumps({"result": json.dumps(answer)}), encoding="utf-8")
        fake = bin_dir / "claude"
        fake.write_text(f"#!/bin/sh\ncat '{reply}'\n", encoding="utf-8")
        fake.chmod(0o755)
        with mock.patch.dict(os.environ, {"PATH": "/usr/bin:/bin"}):
            result = self.engine.discover(APP_ID, "agent")
        self.assertEqual(result["added"], 1)
        game = self.engine.overview()["games"][APP_ID]  # type: ignore[index]
        self.assertEqual([c["path"] for c in game["candidates"]], [str(self.machine.save_root)])
        self.assertEqual(game["roots"], [])
        self.assertFalse(game["managed"])

    def test_agents_get_no_tool_that_can_write(self) -> None:
        bin_dir = self.machine.home / ".local" / "bin"
        bin_dir.mkdir(parents=True)
        for name in ("claude", "codex"):
            (bin_dir / name).write_text("#!/bin/sh\n", encoding="utf-8")
            (bin_dir / name).chmod(0o755)
        with mock.patch.dict(os.environ, {"PATH": "/usr/bin:/bin"}):
            claude = discovery.agent_command("claude", self.machine.home, "p", Path("/tmp/x"))
            codex = discovery.agent_command("codex", self.machine.home, "p", Path("/tmp/x"))
        tools = claude[claude.index("--tools") + 1].split(",")
        self.assertFalse({"Bash", "Edit", "Write", "NotebookEdit"} & set(tools))
        self.assertEqual(codex[codex.index("--sandbox") + 1], "read-only")

    def test_agent_answers_are_parsed_from_prose_or_envelopes(self) -> None:
        paths = {"paths": [{"path": "/a", "reason": "r"}]}
        self.assertEqual(discovery.parse_agent_output(json.dumps(paths)), ["/a"])
        self.assertEqual(discovery.parse_agent_output("Here you go:\n" + json.dumps(paths) + "\nbye"), ["/a"])
        self.assertEqual(discovery.parse_agent_output(json.dumps({"structured_output": paths})), ["/a"])
        self.assertEqual(discovery.parse_agent_output("no json here"), [])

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
        from hotseat.errors import DiscoveryError

        with mock.patch.object(discovery, "ludusavi_command", return_value=None), self.assertRaises(DiscoveryError):
            self.engine.discover(APP_ID, "ludusavi")
