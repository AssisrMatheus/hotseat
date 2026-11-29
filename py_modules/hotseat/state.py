"""Hotseat's own state: profiles, managed games, and who owns the files on disk.

One JSON file under the data folder, written atomically (temp file, fsync, rename) with the
previous version kept as `state.json.bak`. Every read-modify-write holds an exclusive file lock,
because the Decky backend and the launch wrapper are separate processes that both swap saves.
"""

from __future__ import annotations

import contextlib
import copy
import fcntl
import json
import os
import re
import time
from collections.abc import Iterator
from pathlib import Path
from typing import TypedDict

from .errors import InvalidProfileError, StateLockedError

STATE_VERSION = 1
LOCK_TIMEOUT_SECONDS = 30.0
LOCK_POLL_SECONDS = 0.1
PROFILE_NAME_MAX_LENGTH = 32
DEFAULT_PROFILE_NAME = "Player 1"
# Avatar colours for the "Who's playing?" picker, handed out in order as profiles are created.
PROFILE_COLORS = ("#e5484d", "#3e63dd", "#30a46c", "#f76b15", "#8e4ec6", "#12a594", "#d6409f", "#ffb224")
# Profile ids name folders in the vault; these would collide with Hotseat's own files there.
RESERVED_PROFILE_IDS = frozenset({"unassigned", "roots", "git"})


class Profile(TypedDict):
    id: str
    name: str
    color: str
    avatar: str  # a Steam avatar image URL (`avatars.is_steam_avatar_url`), or "" for the initial


class Candidate(TypedDict):
    path: str
    source: str
    note: str
    kind: str  # "saves" or "settings"
    confidence: str  # "high", "medium", "low", or "" when the source doesn't say
    include: list[str]  # patterns picking the save files inside `path`; empty means all of it


# First-launch setup: asked on every launch while "new", until the player sets the game up ("done")
# or says never to ask for it again ("ignored").
SETUP_STATES = ("new", "done", "ignored")


class Game(TypedDict):
    name: str
    roots: list[str]
    # Root → patterns picking its save files (`hotseat.selection`). A root not listed is whole.
    filters: dict[str, list[str]]
    candidates: list[Candidate]
    on_disk: str | None
    setup: str
    context: dict[str, object]


class Settings(TypedDict):
    agent: str
    first_launch_setup: bool
    agent_binaries: dict[str, str]
    # Where the vault lives; "" means `<data dir>/vault`. Set per machine, e.g. to a synced folder.
    vault_dir: str


class State(TypedDict):
    version: int
    profiles: list[Profile]
    active_profile: str
    games: dict[str, Game]
    settings: Settings


def default_state() -> State:
    first = Profile(id=slugify(DEFAULT_PROFILE_NAME), name=DEFAULT_PROFILE_NAME, color=PROFILE_COLORS[0], avatar="")
    return State(
        version=STATE_VERSION,
        profiles=[first],
        active_profile=first["id"],
        games={},
        settings=default_settings(),
    )


def default_settings() -> Settings:
    return Settings(agent="auto", first_launch_setup=True, agent_binaries={}, vault_dir="")


def new_game(name: str) -> Game:
    return Game(name=name, roots=[], filters={}, candidates=[], on_disk=None, setup="new", context={})


def new_candidate(
    path: str,
    source: str,
    note: str,
    kind: str = "saves",
    confidence: str = "",
    include: list[str] | None = None,
) -> Candidate:
    return Candidate(path=path, source=source, note=note, kind=kind, confidence=confidence, include=include or [])


def normalize(state: State) -> State:
    """Fill fields added after a state file was written, so older files keep loading."""
    settings = {**default_settings(), **state.get("settings", {})}
    state["settings"] = settings  # type: ignore[typeddict-item]  # merged from the defaults above
    for profile in state["profiles"]:
        profile.setdefault("avatar", "")
    for game in state["games"].values():
        for key, value in new_game(game.get("name", "")).items():
            game.setdefault(key, value)  # type: ignore[misc]  # same keys as Game
        # A game managed before first-launch setup existed was configured by hand.
        if game["roots"] and game["setup"] == "new":
            game["setup"] = "done"
        # "skipped" was stored by closing or skipping setup, which no longer opts a game out; only
        # an explicit "never for this game" does.
        if game["setup"] == "skipped":
            game["setup"] = "new"
        for candidate in game["candidates"]:
            candidate.setdefault("kind", "saves")
            candidate.setdefault("confidence", "")
            candidate.setdefault("include", [])
    return state


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "profile"


def validate_profile_name(name: str) -> str:
    cleaned = " ".join(name.split())
    if not cleaned:
        raise InvalidProfileError("A profile needs a name.")
    if len(cleaned) > PROFILE_NAME_MAX_LENGTH:
        raise InvalidProfileError(f"Profile names are at most {PROFILE_NAME_MAX_LENGTH} characters.")
    return cleaned


def next_color(state: State) -> str:
    return PROFILE_COLORS[len(state["profiles"]) % len(PROFILE_COLORS)]


def unique_profile_id(state: State, name: str) -> str:
    base = slugify(name)
    if base in RESERVED_PROFILE_IDS:
        base = f"{base}-profile"
    taken = {profile["id"] for profile in state["profiles"]}
    candidate = base
    suffix = 2
    while candidate in taken:
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate


class StateStore:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.path = data_dir / "state.json"
        self.backup_path = data_dir / "state.json.bak"
        self.lock_path = data_dir / "lock"

    def read(self) -> State:
        if not self.path.exists():
            return default_state()
        with self.path.open("r", encoding="utf-8") as handle:
            loaded: State = json.load(handle)
        return normalize(loaded)

    def write(self, state: State) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".json.tmp")
        with temporary.open("w", encoding="utf-8") as handle:
            json.dump(state, handle, indent=2, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        if self.path.exists():
            os.replace(self.path, self.backup_path)
        os.replace(temporary, self.path)

    @contextlib.contextmanager
    def locked(self) -> Iterator[None]:
        """Exclusive lock across processes. Not re-entrant: take it once, at the operation's edge."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        with self.lock_path.open("a") as handle:
            deadline = time.monotonic() + LOCK_TIMEOUT_SECONDS
            while True:
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError as error:
                    if time.monotonic() > deadline:
                        raise StateLockedError(
                            "Another Hotseat operation is still running. Try again in a moment."
                        ) from error
                    time.sleep(LOCK_POLL_SECONDS)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    @contextlib.contextmanager
    def transaction(self) -> Iterator[State]:
        """Lock, read, yield a copy to mutate, and write it back only if the block didn't raise."""
        with self.locked():
            state = self.read()
            working = copy.deepcopy(state)
            yield working
            if working != state:
                self.write(working)
