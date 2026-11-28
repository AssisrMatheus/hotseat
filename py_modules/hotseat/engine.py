"""The operations the Decky backend and the CLI expose. Each takes the state lock once.

Results are plain dicts shaped `{"ok": True, ...}`; failures raise a `HotseatError` that the
transport adapter (`main.py`, `bin/hotseat`) turns into a value or a message.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from . import discovery, running
from .errors import (
    DiscoveryError,
    GameNotManagedError,
    GameRunningError,
    InvalidProfileError,
    InvalidRootError,
    ProfileNotFoundError,
    VaultError,
)
from .fsops import tree_digests
from .roots import collapse, validate_root
from .state import (
    Candidate,
    Game,
    Profile,
    State,
    StateStore,
    new_game,
    next_color,
    unique_profile_id,
    validate_profile_name,
)
from .steam import SteamLayout, detect
from .swap import replace_live
from .vault import Vault, root_key

logger = logging.getLogger("hotseat")

HISTORY_DEFAULT_LIMIT = 30
UNASSIGNED_PROFILE = "unassigned"


def default_data_dir(home: Path) -> Path:
    """Shared by the Decky backend and the launch wrapper, and kept when the plugin is removed."""
    return home / ".local" / "share" / "hotseat"


class Engine:
    def __init__(
        self,
        home: Path,
        data_dir: Path | None = None,
        layout: SteamLayout | None = None,
        is_running: Callable[[str], bool] = running.is_running,
    ) -> None:
        self.home = home
        self.data_dir = data_dir or default_data_dir(home)
        self.layout = layout or detect(home)
        self.store = StateStore(self.data_dir)
        self.vault = Vault(self.data_dir / "vault")
        self.is_running = is_running

    # --- reading ----------------------------------------------------------------------------

    def overview(self) -> dict[str, object]:
        with self.store.locked():
            state = self.store.read()
        return {
            "ok": True,
            "profiles": state["profiles"],
            "active_profile": state["active_profile"],
            "games": {
                app_id: {**game, "managed": bool(game["roots"])} for app_id, game in state["games"].items()
            },
            "settings": state["settings"],
            "agents": discovery.available_agents(self.home),
            "ludusavi": discovery.ludusavi_command(self.home) is not None,
        }

    def history(self, app_id: str, profile_id: str, limit: int = HISTORY_DEFAULT_LIMIT) -> dict[str, object]:
        points = self.vault.history(app_id, profile_id, limit)
        return {
            "ok": True,
            "points": [{"commit": p.commit, "timestamp": p.timestamp, "message": p.message} for p in points],
        }

    # --- profiles ---------------------------------------------------------------------------

    def add_profile(self, name: str) -> dict[str, object]:
        cleaned = validate_profile_name(name)
        with self.store.transaction() as state:
            profile = Profile(id=unique_profile_id(state, cleaned), name=cleaned, color=next_color(state))
            state["profiles"].append(profile)
        return {"ok": True, "profile": profile}

    def rename_profile(self, profile_id: str, name: str) -> dict[str, object]:
        cleaned = validate_profile_name(name)
        with self.store.transaction() as state:
            _profile(state, profile_id)["name"] = cleaned
        return {"ok": True}

    def remove_profile(self, profile_id: str) -> dict[str, object]:
        """Forget a profile. Its saves stay in the vault's history; nothing on disk changes."""
        with self.store.transaction() as state:
            _profile(state, profile_id)
            if len(state["profiles"]) == 1:
                raise InvalidProfileError("Keep at least one profile.")
            holding = [game["name"] for game in state["games"].values() if game["on_disk"] == profile_id]
            if holding:
                raise InvalidProfileError(
                    "This profile's saves are on disk for: " + ", ".join(holding) + ". Switch those games first."
                )
            state["profiles"] = [p for p in state["profiles"] if p["id"] != profile_id]
            if state["active_profile"] == profile_id:
                state["active_profile"] = state["profiles"][0]["id"]
        return {"ok": True}

    def set_active_profile(self, profile_id: str) -> dict[str, object]:
        """Who is playing next. Saves are swapped per game, at launch (`prepare_launch`)."""
        with self.store.transaction() as state:
            _profile(state, profile_id)
            state["active_profile"] = profile_id
        return {"ok": True}

    def set_agent(self, agent: str) -> dict[str, object]:
        if agent not in ("auto", *discovery.AGENT_NAMES):
            raise DiscoveryError(f"Unknown agent {agent}.")
        with self.store.transaction() as state:
            state["settings"]["agent"] = agent
        return {"ok": True}

    # --- the session cycle ------------------------------------------------------------------

    def prepare_launch(self, app_id: str, profile_id: str) -> dict[str, object]:
        """Called before the game starts: back up whoever's saves are on disk, then put
        `profile_id`'s saves in place. A game that isn't managed passes through untouched."""
        with self.store.transaction() as state:
            _profile(state, profile_id)
            state["active_profile"] = profile_id
            game = state["games"].get(app_id)
            if game is None or not game["roots"]:
                return {"ok": True, "managed": False, "swapped": False}
            if self.is_running(app_id):
                raise GameRunningError(f"{game['name']} is already running.")
            owner = game["on_disk"] or UNASSIGNED_PROFILE
            self._snapshot(app_id, game, owner, f"before launch as {profile_id}")
            if owner == profile_id:
                return {"ok": True, "managed": True, "swapped": False}
            replace_live(self.vault, self.data_dir, app_id, game["roots"], profile_id)
            game["on_disk"] = profile_id
        return {"ok": True, "managed": True, "swapped": True}

    def session_ended(self, app_id: str) -> dict[str, object]:
        """Called after the game exits: commit the session under whoever owns the files on disk
        (invariant S6), and turn a pending session diff into candidates."""
        if self.is_running(app_id):
            raise GameRunningError("The game is still shutting down.")
        with self.store.transaction() as state:
            game = state["games"].get(app_id)
            if game is None:
                return {"ok": True, "managed": False, "commit": None, "candidates": 0}
            commit = None
            if game["roots"]:
                commit = self._snapshot(app_id, game, game["on_disk"] or UNASSIGNED_PROFILE, "after session")
            found = 0
            if discovery.baseline_path(self.data_dir, app_id).exists():
                try:
                    found = _merge_candidates(game, discovery.discover_session(app_id, self.layout, self.data_dir))
                except DiscoveryError as error:
                    logger.warning("session diff for %s failed: %s", app_id, error)
        return {"ok": True, "managed": bool(game["roots"]), "commit": commit, "candidates": found}

    def snapshot_now(self, app_id: str) -> dict[str, object]:
        if self.is_running(app_id):
            raise GameRunningError("Close the game first; it may still be writing its save.")
        with self.store.transaction() as state:
            game = _managed(state, app_id)
            commit = self._snapshot(app_id, game, game["on_disk"] or UNASSIGNED_PROFILE, "manual backup")
        return {"ok": True, "commit": commit}

    def _snapshot(self, app_id: str, game: Game, owner: str, reason: str) -> str | None:
        """Commit the live roots under `owner` and check the commit (invariant S1)."""
        commit = self.vault.store(app_id, owner, game["roots"], f"{game['name']} · {owner} · {reason}")
        stored = self.vault.profile_dir(app_id, owner)
        for root in game["roots"]:
            if tree_digests(Path(root)) != tree_digests(stored / root_key(root)):
                raise VaultError(f"The backup of {root} doesn't match the live files.")
        if not self.vault.is_clean(app_id, owner):
            raise VaultError("The backup didn't commit cleanly.")
        return commit

    # --- games and discovery ----------------------------------------------------------------

    def track_game(self, app_id: str, name: str) -> dict[str, object]:
        with self.store.transaction() as state:
            if app_id not in state["games"]:
                state["games"][app_id] = new_game(name or self.layout.installed_app_name(app_id) or app_id)
        return {"ok": True}

    def discover(self, app_id: str, source: str) -> dict[str, object]:
        """Run one discovery source. Results only ever become candidates (S3, S7)."""
        with self.store.locked():
            state = self.store.read()
        name = state["games"].get(app_id, new_game(app_id))["name"]
        if source == "ludusavi":
            found = discovery.discover_ludusavi(app_id, self.layout, self.data_dir)
        elif source == "agent":
            found = discovery.discover_agent(app_id, name, state["settings"]["agent"], self.layout, self.data_dir)
        elif source == "session":
            count = discovery.record_baseline(app_id, self.layout, self.data_dir)
            self.track_game(app_id, name)
            return {"ok": True, "added": 0, "baseline_files": count}
        else:
            raise DiscoveryError(f"Unknown discovery source {source}.")
        with self.store.transaction() as state:
            game = state["games"].setdefault(app_id, new_game(name))
            added = _merge_candidates(game, found)
        return {"ok": True, "added": added}

    def confirm_roots(self, app_id: str, paths: list[str], owner: str) -> dict[str, object]:
        """Start (or change) managing a game. The files on disk now are `owner`'s; they're committed
        under the old roots first, then under the new ones."""
        validated = [validate_root(path, self.layout, app_id, self.data_dir) for path in paths]
        roots = collapse(validated)
        if len(roots) != len(validated):
            raise InvalidRootError("Two of the folders overlap; keep only the outer one.")
        if not roots:
            raise InvalidRootError("Pick at least one folder.")
        if self.is_running(app_id):
            raise GameRunningError("Close the game before changing its save folders.")
        with self.store.transaction() as state:
            _profile(state, owner)
            game = state["games"].setdefault(app_id, new_game(self.layout.installed_app_name(app_id) or app_id))
            if game["roots"]:
                self._snapshot(app_id, game, game["on_disk"] or UNASSIGNED_PROFILE, "before changing folders")
            game["roots"] = roots
            game["on_disk"] = owner
            game["candidates"] = [c for c in game["candidates"] if c["path"] not in roots]
            commit = self._snapshot(app_id, game, owner, "started managing")
        return {"ok": True, "commit": commit}

    def widen_candidate(self, app_id: str, path: str) -> dict[str, object]:
        """Replace a candidate with its parent folder, when a source picked one level too deep."""
        parent = validate_root(str(Path(path).parent), self.layout, app_id, self.data_dir)
        with self.store.transaction() as state:
            game = state["games"].get(app_id)
            if game is not None:
                for candidate in game["candidates"]:
                    if candidate["path"] == path:
                        candidate["path"] = parent
                        candidate["note"] = f"Widened from {Path(path).name}/."
                # Widening can make two candidates equal or nested; keep one entry per outer folder.
                kept = set(collapse([c["path"] for c in game["candidates"]]))
                unique: dict[str, Candidate] = {}
                for candidate in game["candidates"]:
                    if candidate["path"] in kept:
                        unique.setdefault(candidate["path"], candidate)
                game["candidates"] = list(unique.values())
        return {"ok": True, "path": parent}

    def dismiss_candidate(self, app_id: str, path: str) -> dict[str, object]:
        with self.store.transaction() as state:
            game = state["games"].get(app_id)
            if game is not None:
                game["candidates"] = [c for c in game["candidates"] if c["path"] != path]
        return {"ok": True}

    def unmanage(self, app_id: str) -> dict[str, object]:
        """Stop swapping this game. Live files stay as they are; the vault keeps its history."""
        with self.store.transaction() as state:
            game = _managed(state, app_id)
            game["roots"] = []
            game["on_disk"] = None
        return {"ok": True}

    # --- rollback ---------------------------------------------------------------------------

    def restore(self, app_id: str, profile_id: str, commit: str) -> dict[str, object]:
        """Roll a profile back to a restore point. History only grows (S5). When that profile's
        files are on disk, the live files are backed up first and then swapped (S1, S4)."""
        if self.is_running(app_id):
            raise GameRunningError("Close the game before restoring a save.")
        with self.store.transaction() as state:
            _profile(state, profile_id)
            game = _managed(state, app_id)
            on_disk = game["on_disk"] == profile_id
            if on_disk:
                self._snapshot(app_id, game, profile_id, "before rollback")
            new_commit = self.vault.rollback(
                app_id, profile_id, commit, f"{game['name']} · {profile_id} · rolled back to {commit[:8]}"
            )
            if on_disk:
                replace_live(self.vault, self.data_dir, app_id, game["roots"], profile_id)
        return {"ok": True, "commit": new_commit}


def _profile(state: State, profile_id: str) -> Profile:
    for profile in state["profiles"]:
        if profile["id"] == profile_id:
            return profile
    raise ProfileNotFoundError(f"No profile {profile_id}.")


def _managed(state: State, app_id: str) -> Game:
    game = state["games"].get(app_id)
    if game is None or not game["roots"]:
        raise GameNotManagedError("Hotseat isn't managing this game's saves yet.")
    return game


def _merge_candidates(game: Game, found: list[Candidate]) -> int:
    known = {c["path"] for c in game["candidates"]} | set(game["roots"])
    fresh = [c for c in found if c["path"] not in known]
    game["candidates"].extend(fresh)
    return len(fresh)
