from __future__ import annotations

import json
import os
import threading
import time
from unittest import mock

from hotseat import agents
from hotseat.context import build
from hotseat.errors import DiscoveryError

from . import fake_agents
from .fixtures import SHORTCUT_ID, MachineTestCase


class AgentTests(MachineTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.bin = self.machine.home / ".local" / "bin"
        self.context = build(SHORTCUT_ID, self.machine.shortcut_details(), self.engine.layout)  # type: ignore[arg-type]
        self.reply = {
            "game": "Hollow Lands",
            "notes": "",
            "paths": [{"path": str(self.machine.shortcut_save_root), "kind": "saves", "confidence": "high",
                       "reason": "slot0.sav", "source_url": "https://www.pcgamingwiki.com/wiki/Hollow_Lands"}],
        }  # fmt: skip
        self._env = mock.patch.dict(os.environ, {"PATH": "/usr/bin:/bin"})
        self._env.start()

    def tearDown(self) -> None:
        self._env.stop()
        super().tearDown()

    def argv(self, name: str) -> list[str]:
        loaded: list[str] = json.loads((self.bin / f"{name}.argv.json").read_text())
        return loaded

    def test_claude_runs_with_read_and_web_tools_only(self) -> None:
        """Invariant S7."""
        fake_agents.install(self.bin, "claude", fake_agents.CLAUDE, self.reply)
        answer = agents.ask("claude", self.context, self.machine.home, {}, agents.CancelToken())
        self.assertEqual([p.path for p in answer.paths], [str(self.machine.shortcut_save_root)])
        argv = self.argv("claude")
        tools = set(argv[argv.index("--tools") + 1].split(","))
        self.assertEqual(tools, {"WebSearch", "WebFetch", "Read", "Glob", "Grep"})
        self.assertIn("--strict-mcp-config", argv)
        self.assertIn("--json-schema", argv)

    def test_codex_runs_in_its_read_only_sandbox_with_the_reply_schema(self) -> None:
        """Invariant S7."""
        fake_agents.install(self.bin, "codex", fake_agents.CODEX, self.reply)
        answer = agents.ask("codex", self.context, self.machine.home, {}, agents.CancelToken())
        self.assertEqual(answer.paths[0].confidence, "high")
        argv = self.argv("codex")
        self.assertEqual(argv[argv.index("--sandbox") + 1], "read-only")
        self.assertIn("--output-schema", argv)

    def test_antigravity_over_acp_may_read_but_never_edit_or_execute(self) -> None:
        """Invariant S7, enforced by answering ACP permission requests."""
        fake_agents.install(self.bin, "agy", fake_agents.AGY, self.reply)
        answer = agents.ask("antigravity", self.context, self.machine.home, {}, agents.CancelToken())
        self.assertEqual(answer.game, "Hollow Lands")
        self.assertEqual(self.argv("agy"), ["acp"])
        outcomes = dict(json.loads((self.bin / "agy.permissions.json").read_text()))
        self.assertEqual(outcomes["read"], {"outcome": "selected", "optionId": "yes"})
        self.assertEqual(outcomes["edit"], {"outcome": "selected", "optionId": "no"})
        self.assertEqual(outcomes["execute"], {"outcome": "selected", "optionId": "no"})

    def test_cancel_kills_the_agent_and_everything_it_started(self) -> None:
        fake_agents.install(self.bin, "claude", fake_agents.HANGING)
        token = agents.CancelToken()

        def cancel_soon() -> None:
            deadline = time.monotonic() + 10
            while not (self.bin / "child.pid").exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            token.cancel()

        threading.Thread(target=cancel_soon).start()
        with self.assertRaises(DiscoveryError):
            agents.ask("claude", self.context, self.machine.home, {}, token)
        child = int((self.bin / "child.pid").read_text())
        time.sleep(0.2)
        with self.assertRaises(ProcessLookupError):
            os.kill(child, 0)

    def test_a_reply_in_the_wrong_shape_is_an_error_not_a_guess(self) -> None:
        fake_agents.install(self.bin, "codex", fake_agents.CODEX, {"answer": "somewhere in AppData"})
        with self.assertRaises(DiscoveryError):
            agents.ask("codex", self.context, self.machine.home, {}, agents.CancelToken())

    def test_replies_are_read_from_prose_fences_and_envelopes(self) -> None:
        body = json.dumps(self.reply)
        for text in (body, f"Sure!\n```json\n{body}\n```", json.dumps({"result": body}),
                     json.dumps({"structured_output": self.reply})):  # fmt: skip
            with self.subTest(text=text[:20]):
                answer = agents.parse_reply(text)
                assert answer is not None
                self.assertEqual(answer.paths[0].path, str(self.machine.shortcut_save_root))
        self.assertIsNone(agents.parse_reply("no json at all"))

    def test_the_agent_writes_its_notes_in_steams_language(self) -> None:
        prompt = agents.render_prompt(self.context, agents.language_name("brazilian"))
        self.assertIn("Write `reason` and `notes` in Brazilian Portuguese", prompt)
        self.assertEqual(agents.language_name("klingon"), "English")
