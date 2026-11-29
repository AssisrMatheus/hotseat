"""Running a local AI agent, headless and read-only, to find a game's save folders.

How each agent is spawned follows t3code (github.com/pingdotgg/t3code, `apps/server`), which
drives the same CLIs:

- Each agent runs in its own process group, and the whole group is killed when it exits, times
  out or is cancelled. Agents start helpers (MCP servers, web fetchers) that outlive their parent
  otherwise. t3code: `spawnClaudeProcessGroup`.
- Binaries resolve from an explicit override, then PATH, then the user-level folders a service's
  PATH lacks. t3code: `AntigravityInstallation` (override → managed → path).
- Read-only is enforced by each agent's own mechanism, not by asking nicely (invariant S7):
  Claude gets only read and web tools; Codex runs in its `read-only` sandbox, the policy t3code
  uses for approval-required sessions; Antigravity is driven over ACP (`agy acp`), where Hotseat
  answers every permission request and refuses anything but reading and searching.
- The child's environment is rebuilt, not inherited wholesale: Decky's backend environment has a
  minimal PATH and Decky's own variables.
"""

from __future__ import annotations

import json
import logging
import os
import signal
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from string import Template
from typing import IO

from .context import GameContext
from .errors import DiscoveryError
from .selection import MAX_PATTERN_LENGTH, MAX_PATTERNS

logger = logging.getLogger("hotseat")

AGENT_TIMEOUT_SECONDS = 600
KILL_GRACE_SECONDS = 5
ACP_PROTOCOL_VERSION = 1
LISTING_MAX_ENTRIES = 300
LISTING_DEPTH = 3
USER_BIN_DIRS = (".local/bin", ".npm-global/bin", ".claude/local", ".bun/bin", ".cargo/bin", ".antigravity/bin")
PROMPT_PATH = Path(__file__).parent / "prompts" / "find_saves.md"
DEFAULT_LANGUAGE = "English"
# Steam's language short names (SteamClient.Settings.GetCurrentLanguage) → what the agent writes in.
LANGUAGE_NAMES = {"english": "English", "brazilian": "Brazilian Portuguese", "portuguese": "European Portuguese"}

# ACP tool-call kinds Hotseat lets an agent run. Everything else (edit, delete, move, execute,
# other) is refused. https://agentclientprotocol.com/protocol/tool-calls
ACP_ALLOWED_KINDS = frozenset({"read", "search", "fetch", "think"})

# The reply shape. Strict (every property required, no extras) so Codex's structured output
# accepts it; Claude validates against the same schema.
REPLY_SCHEMA: dict[str, object] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["game", "paths", "notes"],
    "properties": {
        "game": {"type": "string"},
        "notes": {"type": "string"},
        "paths": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["path", "include", "kind", "confidence", "reason", "source_url"],
                "properties": {
                    "path": {"type": "string"},
                    "include": {"type": "array", "items": {"type": "string"}},
                    "kind": {"type": "string", "enum": ["saves", "settings"]},
                    "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                    "reason": {"type": "string"},
                    "source_url": {"type": "string"},
                },
            },
        },
    },
}
KINDS = frozenset({"saves", "settings"})
CONFIDENCES = frozenset({"high", "medium", "low"})


@dataclass(frozen=True)
class FoundPath:
    path: str
    include: tuple[str, ...]
    kind: str
    confidence: str
    reason: str
    source_url: str


@dataclass(frozen=True)
class AgentAnswer:
    game: str
    paths: list[FoundPath]
    notes: str


class CancelToken:
    """Lets the frontend's "Skip" stop a running agent: kills its process group."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cancelled = False
        self._process: subprocess.Popen[str] | None = None

    @property
    def cancelled(self) -> bool:
        return self._cancelled

    def attach(self, process: subprocess.Popen[str] | None) -> None:
        with self._lock:
            self._process = process
            if self._cancelled and process is not None:
                kill_group(process)

    def cancel(self) -> None:
        with self._lock:
            self._cancelled = True
            if self._process is not None:
                kill_group(self._process)


# --- binaries and environment --------------------------------------------------------------


def resolve_binary(name: str, home: Path, override: str = "") -> str | None:
    if override:
        candidate = Path(override).expanduser()
        return str(candidate) if candidate.is_file() and os.access(candidate, os.X_OK) else None
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        candidate = Path(folder) / name
        if folder and candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    for folder in USER_BIN_DIRS:
        candidate = home / folder / name
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def child_env(home: Path) -> dict[str, str]:
    """A clean environment: the user's home and a PATH that reaches user-level installs."""
    path = [str(home / folder) for folder in USER_BIN_DIRS] + ["/usr/local/bin", "/usr/bin", "/bin"]
    env = {"HOME": str(home), "PATH": os.pathsep.join(path), "LANG": os.environ.get("LANG", "C.UTF-8"), "NO_COLOR": "1"}
    for key in ("USER", "LOGNAME", "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "DBUS_SESSION_BUS_ADDRESS",
                "CLAUDE_CONFIG_DIR", "CODEX_HOME", "ANTHROPIC_API_KEY", "OPENAI_API_KEY"):  # fmt: skip
        if key in os.environ:
            env[key] = os.environ[key]
    return env


# --- process groups ------------------------------------------------------------------------


def kill_group(process: subprocess.Popen[str]) -> None:
    """SIGTERM the process's whole group, then SIGKILL whatever is left after a grace period."""
    try:
        group = os.getpgid(process.pid)
    except ProcessLookupError:
        return
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(group, sig)
        except ProcessLookupError:
            return
        deadline = time.monotonic() + KILL_GRACE_SECONDS
        while time.monotonic() < deadline:
            if process.poll() is not None:
                break
            time.sleep(0.1)


def run_group(command: list[str], cwd: Path, env: dict[str, str], token: CancelToken) -> tuple[int, str, str]:
    """Run a command in its own session and process group; the group never outlives the call."""
    process = subprocess.Popen(
        command, cwd=cwd, env=env, text=True, start_new_session=True,
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )  # fmt: skip
    token.attach(process)
    try:
        stdout, stderr = process.communicate(timeout=AGENT_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired as error:
        kill_group(process)
        raise DiscoveryError(f"The agent didn't answer within {AGENT_TIMEOUT_SECONDS // 60} minutes.") from error
    finally:
        token.attach(None)
        kill_group(process)  # helpers it left behind
    if token.cancelled:
        raise DiscoveryError("Cancelled.")
    return process.returncode, stdout, stderr


# --- the prompt ----------------------------------------------------------------------------


def _listing(context: GameContext) -> str:
    lines: list[str] = []
    for prefix in context.prefixes:
        root = Path(prefix) / "drive_c" / "users" / "steamuser"
        if not root.is_dir():
            continue
        base = len(root.parts)
        for dirpath, dirnames, _ in os.walk(root, followlinks=False):
            current = Path(dirpath)
            if len(current.parts) - base >= LISTING_DEPTH:
                dirnames.clear()
            lines.extend(f"{current / name}/" for name in sorted(dirnames))
            if len(lines) >= LISTING_MAX_ENTRIES:
                return "\n".join(lines[:LISTING_MAX_ENTRIES] + ["… (truncated)"])
    return "\n".join(lines) or "(no known prefix)"


def language_name(steam_language: str) -> str:
    return LANGUAGE_NAMES.get(steam_language.lower(), DEFAULT_LANGUAGE)


def render_prompt(context: GameContext, language: str = DEFAULT_LANGUAGE) -> str:
    facts = json.dumps(context.to_dict(), indent=2, ensure_ascii=False)
    return Template(PROMPT_PATH.read_text(encoding="utf-8")).substitute(
        facts=facts, listing=_listing(context), language=language
    )


# --- reading the reply ---------------------------------------------------------------------


def _json_objects(text: str) -> list[object]:
    found: list[object] = []
    decoder = json.JSONDecoder()
    index = text.find("{")
    while index != -1:
        try:
            parsed, end = decoder.raw_decode(text, index)
            found.append(parsed)
            index = text.find("{", end)
        except json.JSONDecodeError:
            index = text.find("{", index + 1)
    return found


def _patterns(raw: object) -> tuple[str, ...]:
    """The `include` list as strings; anything else becomes "the whole folder"."""
    if not isinstance(raw, list):
        return ()
    return tuple(str(item)[:MAX_PATTERN_LENGTH] for item in raw[:MAX_PATTERNS] if isinstance(item, str))


def _answer_from(obj: object) -> AgentAnswer | None:
    if not isinstance(obj, dict) or not isinstance(obj.get("paths"), list):
        return None
    paths: list[FoundPath] = []
    for item in obj["paths"]:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            continue
        kind = item.get("kind") if item.get("kind") in KINDS else "saves"
        confidence = item.get("confidence") if item.get("confidence") in CONFIDENCES else "low"
        paths.append(
            FoundPath(
                path=item["path"],
                include=_patterns(item.get("include")),
                kind=str(kind),
                confidence=str(confidence),
                reason=str(item.get("reason", ""))[:500],
                source_url=str(item.get("source_url", ""))[:500],
            )
        )
    return AgentAnswer(game=str(obj.get("game", ""))[:200], paths=paths, notes=str(obj.get("notes", ""))[:1000])


def parse_reply(text: str) -> AgentAnswer | None:
    """The answer object from an agent's output: bare JSON, JSON inside prose, or wrapped in
    Claude's `--output-format json` envelope (`structured_output` or `result`)."""
    candidates: list[object] = []
    try:
        candidates.append(json.loads(text))
    except json.JSONDecodeError:
        candidates.extend(_json_objects(text))
    for obj in candidates:
        answer = _answer_from(obj)
        if answer is not None:
            return answer
        if isinstance(obj, dict):
            for key in ("structured_output", "result"):
                inner = obj.get(key)
                answer = _answer_from(inner) if isinstance(inner, dict) else parse_reply(inner) if isinstance(inner, str) else None
                if answer is not None:
                    return answer
    return None


# --- the agents ----------------------------------------------------------------------------


def _claude(binary: str, prompt: str, workdir: Path, env: dict[str, str], token: CancelToken) -> str:
    command = [
        binary, "-p", prompt,
        "--output-format", "json",
        "--json-schema", json.dumps(REPLY_SCHEMA),
        "--tools", "WebSearch,WebFetch,Read,Glob,Grep",
        "--strict-mcp-config",
        "--no-session-persistence",
    ]  # fmt: skip
    code, stdout, stderr = run_group(command, workdir, env, token)
    if code != 0 and not stdout.strip():
        raise DiscoveryError(f"Claude failed: {stderr.strip()[:300]}")
    return stdout


def _codex(binary: str, prompt: str, workdir: Path, env: dict[str, str], token: CancelToken) -> str:
    schema = workdir / "schema.json"
    schema.write_text(json.dumps(REPLY_SCHEMA), encoding="utf-8")
    answer = workdir / "answer.json"
    command = [
        binary, "--search", "exec",
        "--sandbox", "read-only",
        "--skip-git-repo-check",
        "--ephemeral",
        "--color", "never",
        "--output-schema", str(schema),
        "--output-last-message", str(answer),
        prompt,
    ]  # fmt: skip
    code, stdout, stderr = run_group(command, workdir, env, token)
    if answer.exists():
        return answer.read_text(encoding="utf-8")
    raise DiscoveryError(f"Codex failed ({code}): {(stderr or stdout).strip()[:300]}")


class _AcpSession:
    """A minimal Agent Client Protocol client: newline-delimited JSON-RPC over the agent's stdio.
    https://agentclientprotocol.com. Only what one prompt needs."""

    def __init__(self, process: subprocess.Popen[str]) -> None:
        self.process = process
        self.next_id = 0
        self.text: list[str] = []

    def _send(self, message: dict[str, object]) -> None:
        stdin: IO[str] | None = self.process.stdin
        if stdin is None:
            raise DiscoveryError("The agent closed its input.")
        stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
        stdin.flush()

    def request(self, method: str, params: dict[str, object], deadline: float) -> dict[str, object]:
        self.next_id += 1
        wanted = self.next_id
        self._send({"id": wanted, "method": method, "params": params})
        stdout = self.process.stdout
        if stdout is None:
            raise DiscoveryError("The agent closed its output.")
        while time.monotonic() < deadline:
            line = stdout.readline()
            if not line:
                raise DiscoveryError("The agent exited before answering.")
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(message, dict):
                continue
            if message.get("id") == wanted and "method" not in message:
                if "error" in message:
                    raise DiscoveryError(f"The agent refused {method}: {message['error']}")
                result = message.get("result")
                return result if isinstance(result, dict) else {}
            self._handle(message)
        raise DiscoveryError(f"The agent didn't answer within {AGENT_TIMEOUT_SECONDS // 60} minutes.")

    def _handle(self, message: dict[str, object]) -> None:
        method = message.get("method")
        params = message.get("params") if isinstance(message.get("params"), dict) else {}
        assert isinstance(params, dict)
        if method == "session/update":
            update = params.get("update")
            if isinstance(update, dict) and update.get("sessionUpdate") == "agent_message_chunk":
                content = update.get("content")
                if isinstance(content, dict) and content.get("type") == "text":
                    self.text.append(str(content.get("text", "")))
        elif method == "session/request_permission" and "id" in message:
            self._send({"id": message["id"], "result": {"outcome": _permission_outcome(params)}})
        elif "id" in message:
            # We advertise no fs or terminal capability; anything else asked of us is refused.
            self._send({"id": message["id"], "error": {"code": -32601, "message": "Not supported by Hotseat"}})


def _permission_outcome(params: dict[str, object]) -> dict[str, object]:
    """Allow reading and searching once; refuse every other kind of tool call (invariant S7)."""
    tool_call = params.get("toolCall")
    kind = tool_call.get("kind") if isinstance(tool_call, dict) else None
    options = [o for o in params.get("options", []) if isinstance(o, dict)] if isinstance(params.get("options"), list) else []
    wanted = ("allow_once",) if kind in ACP_ALLOWED_KINDS else ("reject_once", "reject_always")
    for option in options:
        if option.get("kind") in wanted:
            return {"outcome": "selected", "optionId": option.get("optionId")}
    return {"outcome": "cancelled"}


def _antigravity(binary: str, prompt: str, workdir: Path, env: dict[str, str], token: CancelToken) -> str:
    process = subprocess.Popen(
        [binary, "acp"], cwd=workdir, env=env, text=True, bufsize=1, start_new_session=True,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )  # fmt: skip
    token.attach(process)
    deadline = time.monotonic() + AGENT_TIMEOUT_SECONDS
    try:
        session = _AcpSession(process)
        session.request(
            "initialize",
            {"protocolVersion": ACP_PROTOCOL_VERSION,
             "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False}},
            deadline,
        )  # fmt: skip
        created = session.request("session/new", {"cwd": str(workdir), "mcpServers": []}, deadline)
        session_id = created.get("sessionId")
        if not isinstance(session_id, str):
            raise DiscoveryError("Antigravity didn't start a session.")
        session.request("session/prompt", {"sessionId": session_id, "prompt": [{"type": "text", "text": prompt}]}, deadline)
        return "".join(session.text)
    except (OSError, ValueError) as error:
        raise DiscoveryError("Cancelled." if token.cancelled else f"Antigravity failed: {error}") from error
    finally:
        token.attach(None)
        kill_group(process)
        for stream in (process.stdin, process.stdout):
            if stream is not None:
                stream.close()


AGENTS = {"claude": ("claude", _claude), "codex": ("codex", _codex), "antigravity": ("agy", _antigravity)}
AGENT_ORDER = ("claude", "codex", "antigravity")


def available(home: Path, overrides: dict[str, str]) -> list[str]:
    return [name for name in AGENT_ORDER if resolve_binary(AGENTS[name][0], home, overrides.get(name, ""))]


def ask(
    kind: str,
    context: GameContext,
    home: Path,
    overrides: dict[str, str],
    token: CancelToken,
    language: str = DEFAULT_LANGUAGE,
) -> AgentAnswer:
    if kind == "auto":
        found = available(home, overrides)
        if not found:
            raise DiscoveryError("No AI agent is installed (Claude Code, Codex or Antigravity).")
        kind = found[0]
    if kind not in AGENTS:
        raise DiscoveryError(f"Unknown agent {kind}.")
    binary_name, runner = AGENTS[kind]
    binary = resolve_binary(binary_name, home, overrides.get(kind, ""))
    if binary is None:
        raise DiscoveryError(f"The {kind} CLI isn't installed or isn't on PATH.")
    with tempfile.TemporaryDirectory(prefix="hotseat-agent-") as workdir:
        logger.info("asking %s about %s (%s)", kind, context.name, context.app_id)
        output = runner(binary, render_prompt(context, language), Path(workdir), child_env(home), token)
    answer = parse_reply(output)
    if answer is None:
        raise DiscoveryError(f"{kind} didn't reply in the expected format.")
    return answer
