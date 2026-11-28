"""Fake agent CLIs, written as scripts into a fake home's ~/.local/bin.

Each records its argv to `<bin>/<name>.argv.json` so tests can check how Hotseat launched it, then
answers like the real CLI would.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

CLAUDE = """#!{python}
import json, sys, pathlib
here = pathlib.Path(__file__).parent
(here / "claude.argv.json").write_text(json.dumps(sys.argv[1:]))
reply = json.loads((here / "reply.json").read_text())
print(json.dumps({{"type": "result", "result": "", "structured_output": reply}}))
"""

CODEX = """#!{python}
import json, sys, pathlib
here = pathlib.Path(__file__).parent
(here / "codex.argv.json").write_text(json.dumps(sys.argv[1:]))
out = sys.argv[sys.argv.index("--output-last-message") + 1]
pathlib.Path(out).write_text((here / "reply.json").read_text())
"""

# Speaks just enough ACP: answers initialize and session/new, asks permission for an edit and a
# read, records Hotseat's answers, streams the reply, then ends the turn.
AGY = """#!{python}
import json, sys, pathlib
here = pathlib.Path(__file__).parent
(here / "agy.argv.json").write_text(json.dumps(sys.argv[1:]))
reply = (here / "reply.json").read_text()
def send(msg):
    sys.stdout.write(json.dumps(dict(jsonrpc="2.0", **msg)) + "\\n"); sys.stdout.flush()
def read():
    return json.loads(sys.stdin.readline())
answers = []
while True:
    msg = read()
    if msg["method"] == "initialize":
        send({{"id": msg["id"], "result": {{"protocolVersion": 1}}}})
    elif msg["method"] == "session/new":
        send({{"id": msg["id"], "result": {{"sessionId": "s1"}}}})
    elif msg["method"] == "session/prompt":
        options = [{{"optionId": "yes", "kind": "allow_once", "name": "Allow"}},
                   {{"optionId": "no", "kind": "reject_once", "name": "Reject"}}]
        for n, kind in enumerate(["edit", "read", "execute"]):
            send({{"id": 100 + n, "method": "session/request_permission",
                   "params": {{"sessionId": "s1", "toolCall": {{"toolCallId": str(n), "kind": kind}}, "options": options}}}})
            answers.append([kind, read()["result"]["outcome"]])
        (here / "agy.permissions.json").write_text(json.dumps(answers))
        half = len(reply) // 2
        for chunk in (reply[:half], reply[half:]):
            send({{"method": "session/update", "params": {{"sessionId": "s1",
                   "update": {{"sessionUpdate": "agent_message_chunk", "content": {{"type": "text", "text": chunk}}}}}}}})
        send({{"id": msg["id"], "result": {{"stopReason": "end_turn"}}}})
        break
"""

# Starts a long-lived child (an MCP server stand-in) and hangs, so cancellation must kill both.
HANGING = """#!{python}
import subprocess, sys, time, pathlib
child = subprocess.Popen(["sleep", "300"])
(pathlib.Path(__file__).parent / "child.pid").write_text(str(child.pid))
time.sleep(300)
"""


def install(bin_dir: Path, name: str, script: str, reply: object | None = None) -> Path:
    bin_dir.mkdir(parents=True, exist_ok=True)
    if reply is not None:
        (bin_dir / "reply.json").write_text(json.dumps(reply), encoding="utf-8")
    path = bin_dir / name
    path.write_text(script.format(python=sys.executable), encoding="utf-8")
    path.chmod(0o755)
    return path
