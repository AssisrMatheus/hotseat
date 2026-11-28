"""Is a game running? Checked from /proc, not from Steam's UI.

Steam starts every game process with `SteamAppId=<id>` (and `SteamGameId`) in its environment, and
Proton's children inherit it. Reading /proc works the same from the Decky backend and the launch
wrapper, and doesn't depend on Steam's frontend having delivered an event. A process we can't read
(another user's) is skipped: Steam games run as the same user as Hotseat.
"""

from __future__ import annotations

import os
from pathlib import Path

PROC = Path("/proc")
APP_ID_KEYS = (b"SteamAppId", b"SteamGameId")


def _parent_pid(pid: int) -> int | None:
    try:
        stat = (PROC / str(pid) / "stat").read_text()
    except OSError:
        return None
    # The command name is in parentheses and may itself contain spaces or ')'.
    fields = stat[stat.rfind(")") + 2 :].split()
    return int(fields[1]) if len(fields) > 1 else None


def own_ancestry() -> set[int]:
    """This process and its ancestors. The launch wrapper runs under the game's environment."""
    pids: set[int] = set()
    pid: int | None = os.getpid()
    while pid and pid not in pids:
        pids.add(pid)
        pid = _parent_pid(pid)
    return pids


def running_pids(app_id: str, ignore: set[int] | None = None) -> list[int]:
    wanted = {key + b"=" + app_id.encode() for key in APP_ID_KEYS}
    skip = ignore or set()
    found: list[int] = []
    for entry in PROC.iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if pid in skip:
            continue
        try:
            environ = (entry / "environ").read_bytes()
        except OSError:
            continue
        if wanted.intersection(environ.split(b"\0")):
            found.append(pid)
    return found


def is_running(app_id: str) -> bool:
    return bool(running_pids(app_id, ignore=own_ancestry()))
