"""The operations the Decky backend and the CLI expose. Each takes the state lock once.

Results are plain dicts shaped `{"ok": True, ...}`; failures raise a `HotseatError` that the
transport adapter (`main.py`, `bin/hotseat`) turns into a value or a message.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from . import agents, avatars, discovery, running
from .context import GameContext, ShortcutDetails, build, from_dict
from .errors import (
    DiscoveryError,
    GameNotManagedError,
    GameRunningError,
    InvalidProfileError,
    InvalidRootError,
    ProfileNotFoundError,
    VaultError,
)
from .fsops import is_within, move_tree, tree_digests
from .roots import collapse, game_files, holds_game, validate_root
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
from .selection import clean
from .swap import replace_live, selection_for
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
        self.is_running = is_running

    # --- where things live --------------------------------------------------------------------

    @property
    def vault(self) -> Vault:
        """Read from state on each use: the CLI may move the vault while the backend runs."""
        configured = self.store.read()["settings"]["vault_dir"]
        return Vault(Path(configured) if configured else self.data_dir / "vault")

    def protected_dirs(self) -> list[Path]:
        """Hotseat's own folders, which no save root may overlap."""
        return [self.data_dir, self.vault.path]

    def set_vault_dir(self, raw: str) -> dict[str, object]:
        """Move the vault, history and all, to `raw` (e.g. a Syncthing folder). An existing vault is
        moved with a verified copy; the new place must be empty, missing, or already this vault."""
        target = Path(raw).expanduser()
        if not target.is_absolute():
            raise VaultError(f"{raw} is not an absolute path.")
        target = target.resolve()
        with self.store.transaction() as state:
            current = self.vault.path.resolve()
            if target == current:
                return {"ok": True, "vault_dir": str(target), "moved": False}
            for game in state["games"].values():
                for root in game["roots"]:
                    if is_within(target, Path(root)) or is_within(Path(root), target):
                        raise VaultError(f"{target} overlaps the save folder {root}.")
            if is_within(target, current) or is_within(current, target):
                raise VaultError("The new vault folder can't be inside the current one, or contain it.")
            if target.exists() and any(target.iterdir()):
                raise VaultError(f"{target} isn't empty. Pick an empty or new folder.")
            moved = (current / ".git").is_dir()
            if moved:
                if target.exists():
                    target.rmdir()  # empty, checked above; move_tree creates it
                move_tree(current, target)
            else:
                target.mkdir(parents=True, exist_ok=True)
            default = (self.data_dir / "vault").resolve()
            state["settings"]["vault_dir"] = "" if target == default else str(target)
        return {"ok": True, "vault_dir": str(target), "moved": moved}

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
            "vault_dir": str(self.vault.path),
            "agents": agents.available(self.home, state["settings"]["agent_binaries"]),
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
            profile = Profile(id=unique_profile_id(state, cleaned), name=cleaned, color=next_color(state), avatar="")
            state["profiles"].append(profile)
        return {"ok": True, "profile": profile}

    def rename_profile(self, profile_id: str, name: str) -> dict[str, object]:
        cleaned = validate_profile_name(name)
        with self.store.transaction() as state:
            _profile(state, profile_id)["name"] = cleaned
        return {"ok": True}

    def set_profile_avatar(self, profile_id: str, url: str) -> dict[str, object]:
        """Set a profile's picture to a Steam avatar image, or "" for its coloured initial."""
        if not avatars.is_steam_avatar_url(url):
            raise InvalidProfileError("Profile pictures come from Steam's avatar catalogue.")
        with self.store.transaction() as state:
            _profile(state, profile_id)["avatar"] = url
        return {"ok": True}

    def search_avatars(self, query: str, offset: int = 0, limit: int = 60) -> dict[str, object]:
        catalogue = avatars.load_catalogue(self.data_dir / "cache")
        found, total = avatars.search(catalogue, query, self.layout.installed_app_ids(), max(0, offset), limit)
        return {"ok": True, "avatars": found, "total": total}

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

    def set_first_launch_setup(self, enabled: bool) -> dict[str, object]:
        with self.store.transaction() as state:
            state["settings"]["first_launch_setup"] = bool(enabled)
        return {"ok": True}

    def set_agent(self, agent: str) -> dict[str, object]:
        if agent not in ("auto", *agents.AGENT_ORDER):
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
            replace_live(self.vault, self.data_dir, app_id, game["roots"], profile_id, game["filters"])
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
                    found = _merge_candidates(
                        game, discovery.discover_session(
                            self._context(app_id, game), self.layout, self.data_dir, self.protected_dirs()
                        )
                    )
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
        """Commit the live roots under `owner` and check the commit (invariant S1). Checked again
        here, not only when folders are confirmed: a root confirmed before that check existed, or
        a game reinstalled into a save folder, must still never be backed up whole (S8)."""
        files = game_files(self._context(app_id, game), self.layout)
        for root in game["roots"]:
            if not game["filters"].get(root):
                _refuse_whole_game_folder(root, files)
        commit = self.vault.store(
            app_id, owner, game["roots"], f"{game['name']} · {owner} · {reason}", game["filters"]
        )
        _verify_live(game, self.vault.profile_dir(app_id, owner))
        if not self.vault.is_clean(app_id, owner):
            raise VaultError("The backup didn't commit cleanly.")
        return commit

    # --- games and discovery ----------------------------------------------------------------

    def _context(self, app_id: str, game: Game | None) -> GameContext:
        if game is not None and game["context"]:
            return from_dict(game["context"])
        return build(app_id, ShortcutDetails(name=game["name"]) if game else ShortcutDetails(), self.layout)

    def track_game(self, app_id: str, details: ShortcutDetails) -> dict[str, object]:
        """Record a game and what Steam knows about where it lives. Refreshes the context each time,
        since a shortcut's target or prefix can change."""
        context = build(app_id, details, self.layout)
        with self.store.transaction() as state:
            game = state["games"].setdefault(app_id, new_game(context.name))
            game["context"] = context.to_dict()
            if details.get("name"):
                game["name"] = context.name
        return {"ok": True, "context": context.to_dict()}

    def discover(
        self,
        app_id: str,
        source: str,
        token: agents.CancelToken | None = None,
        language: str = agents.DEFAULT_LANGUAGE,
    ) -> dict[str, object]:
        """Run one discovery source. Results only ever become candidates (S3, S7)."""
        with self.store.locked():
            state = self.store.read()
        game = state["games"].get(app_id)
        context = self._context(app_id, game)
        notes = ""
        if source == "ludusavi":
            found = discovery.discover_ludusavi(context, self.layout, self.protected_dirs())
        elif source == "agent":
            settings = state["settings"]
            found, notes = discovery.discover_agent(
                context, settings["agent"], settings["agent_binaries"], self.layout, self.protected_dirs(),
                token or agents.CancelToken(), language,
            )  # fmt: skip
        elif source == "session":
            count = discovery.record_baseline(context, self.layout, self.data_dir, self.protected_dirs())
            self.track_game(app_id, ShortcutDetails(name=context.name))
            return {"ok": True, "added": 0, "notes": "", "baseline_files": count}
        else:
            raise DiscoveryError(f"Unknown discovery source {source}.")
        with self.store.transaction() as state:
            game = state["games"].setdefault(app_id, new_game(context.name))
            if not game["context"]:
                game["context"] = context.to_dict()
            added = _merge_candidates(game, found)
            _drop_unusable_candidates(game, game_files(context, self.layout))
        return {"ok": True, "added": added, "notes": notes}

    def find_saves(
        self, app_id: str, token: agents.CancelToken | None = None, language: str = agents.DEFAULT_LANGUAGE
    ) -> dict[str, object]:
        """First-launch search: the best source first, the next one only if it found nothing.
        Steam games try Ludusavi (fast, exact) before an agent; non-Steam games, which Ludusavi
        can only match by title, go to the agent first."""
        with self.store.locked():
            state = self.store.read()
        context = self._context(app_id, state["games"].get(app_id))
        has_agent = bool(agents.available(self.home, state["settings"]["agent_binaries"]))
        has_ludusavi = discovery.ludusavi_command(self.home) is not None
        order = ["agent", "ludusavi"] if context.kind == "non-steam" else ["ludusavi", "agent"]
        sources = [s for s in order if (s == "agent" and has_agent) or (s == "ludusavi" and has_ludusavi)]
        tried: list[str] = []
        notes: list[str] = []
        errors: list[str] = []
        for source in sources:
            if token is not None and token.cancelled:
                break
            tried.append(source)
            try:
                result = self.discover(app_id, source, token, language)
            except DiscoveryError as error:
                errors.append(f"{source}: {error}")
                continue
            if result.get("notes"):
                notes.append(str(result["notes"]))
            with self.store.locked():
                candidates = self.store.read()["games"][app_id]["candidates"]
            if candidates:
                break
        with self.store.locked():
            game = self.store.read()["games"].get(app_id)
        return {
            "ok": True,
            "candidates": game["candidates"] if game else [],
            "tried": tried,
            "notes": "\n".join(notes),
            "errors": errors,
        }

    def finish_setup(self, app_id: str, outcome: str) -> dict[str, object]:
        """Record "never ask for this game" (`ignored`). Setting a game up goes through
        `confirm_roots`, which marks it `done`; anything else leaves it `new`, asked next launch."""
        if outcome != "ignored":
            raise DiscoveryError(f"Unknown setup outcome {outcome}.")
        with self.store.transaction() as state:
            game = state["games"].setdefault(app_id, new_game(self.layout.installed_app_name(app_id) or app_id))
            game["setup"] = outcome
        return {"ok": True}

    def confirm_roots(
        self, app_id: str, paths: list[str], owner: str, filters: dict[str, list[str]] | None = None
    ) -> dict[str, object]:
        """Start (or change) managing a game. The files on disk now are `owner`'s; they're committed
        under the old roots first, then under the new ones. `filters` maps a path in `paths` to the
        patterns that pick its save files (`hotseat.selection`); a path without any is whole."""
        with self.store.locked():
            context = self._context(app_id, self.store.read()["games"].get(app_id))
        bases = context.allowed_bases()
        validated = {path: validate_root(path, self.layout, app_id, self.protected_dirs(), bases) for path in paths}
        roots = collapse(list(validated.values()))
        if len(roots) != len(validated):
            raise InvalidRootError("Two of the folders overlap; keep only the outer one.")
        if not roots:
            raise InvalidRootError("Pick at least one folder.")
        patterns = {validated[path]: clean(found) for path, found in (filters or {}).items() if path in validated}
        root_filters = {root: patterns[root] for root in roots if patterns.get(root)}
        files = game_files(context, self.layout)
        for root in roots:
            if root not in root_filters:
                _refuse_whole_game_folder(root, files)
        if self.is_running(app_id):
            raise GameRunningError("Close the game before changing its save folders.")
        with self.store.transaction() as state:
            _profile(state, owner)
            game = state["games"].setdefault(app_id, new_game(self.layout.installed_app_name(app_id) or app_id))
            if game["roots"]:
                self._snapshot(app_id, game, game["on_disk"] or UNASSIGNED_PROFILE, "before changing folders")
            game["roots"] = roots
            game["filters"] = root_filters
            game["on_disk"] = owner
            game["setup"] = "done"
            game["candidates"] = [c for c in game["candidates"] if c["path"] not in roots]
            commit = self._snapshot(app_id, game, owner, "started managing")
        return {"ok": True, "commit": commit}

    def widen_candidate(self, app_id: str, path: str) -> dict[str, object]:
        """Replace a candidate with its parent folder, when a source picked one level too deep."""
        with self.store.locked():
            context = self._context(app_id, self.store.read()["games"].get(app_id))
        parent = validate_root(
            str(Path(path).parent), self.layout, app_id, self.protected_dirs(), context.allowed_bases()
        )
        with self.store.transaction() as state:
            game = state["games"].get(app_id)
            if game is not None:
                for candidate in game["candidates"]:
                    if candidate["path"] == path:
                        candidate["path"] = parent
                        candidate["note"] = f"Widened from {Path(path).name}/."
                        candidate["confidence"] = "low"
                        # Patterns were relative to the old folder; one level up they'd pick
                        # different files.
                        candidate["include"] = []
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
            game["filters"] = {}
            game["on_disk"] = None
        return {"ok": True}

    def move_saves(self, app_id: str, source: str, target: str) -> dict[str, object]:
        """Explicitly hand one game's complete current save to a different profile."""
        with self.store.locked():
            state = self.store.read()
            game = _managed(state, app_id)
            _profile(state, source)
            _profile(state, target)
            if source == target:
                raise InvalidProfileError("Choose a different profile to receive the saves.")
            if self.is_running(app_id):
                raise GameRunningError("Close the game before moving saves.")

            owner = game["on_disk"]
            vault = self.vault
            if owner == source or owner == target:
                self._snapshot(app_id, game, owner, f"before moving saves from {source} to {target}")
            with vault.moving_saves(
                app_id, source, target, game["roots"], game["filters"],
                f"{game['name']} · moved saves from {source} to {target}",
            ) as previous:
                # Sync tools or a launch outside Hotseat can change live files during a long copy.
                if self.is_running(app_id):
                    raise GameRunningError("Close the game before moving saves.")
                if owner == source or owner == target:
                    _verify_live(game, previous / owner)
                if owner == source:
                    # The exact incoming bytes are already live. Only their owner changes.
                    game["on_disk"] = target
                    self.store.write(state)
                elif owner == target:
                    replace_live(vault, self.data_dir, app_id, game["roots"], target, game["filters"])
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
                replace_live(self.vault, self.data_dir, app_id, game["roots"], profile_id, game["filters"])
        return {"ok": True, "commit": new_commit}


def _verify_live(game: Game, stored: Path) -> None:
    for root in game["roots"]:
        selection = selection_for(game["filters"], root)
        if tree_digests(Path(root), selection) != tree_digests(stored / root_key(root)):
            raise VaultError(f"The backup of {root} doesn't match the live files.")


def _refuse_whole_game_folder(root: str, files: list[Path]) -> None:
    """Backed up or swapped whole, a root holding the game would copy the game's own files
    (thousands of them) into the vault and quarantine on every launch (invariant S8)."""
    if holds_game(root, files):
        raise InvalidRootError(
            f"{root} holds the game itself. Add file patterns so only its save files are kept per player."
        )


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


def _drop_unusable_candidates(game: Game, files: list[Path]) -> None:
    """Forget candidates that hold the game and have no patterns, kept from before discovery
    dropped them: they could never be confirmed (S8)."""
    game["candidates"] = [c for c in game["candidates"] if c["include"] or not holds_game(c["path"], files)]


def _merge_candidates(game: Game, found: list[Candidate]) -> int:
    """Add new candidates and refresh known ones with the latest answer (a newer search may have
    better patterns or notes for the same folder). Returns how many are new. Confirmed roots are
    left alone: they're no longer candidates."""
    known = {c["path"]: c for c in game["candidates"]}
    roots = set(game["roots"])
    added = 0
    for candidate in found:
        if candidate["path"] in roots:
            continue
        if candidate["path"] in known:
            known[candidate["path"]].update(candidate)
            continue
        game["candidates"].append(candidate)
        known[candidate["path"]] = candidate
        added += 1
    return added
