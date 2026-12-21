# Decisions

Newest first. Each records what was decided, why, and what would change it.

## 2026-12-21: Explicit save transfers between profiles

The owner approved an exception to [S6](invariants/save-safety.md#s6-a-profiles-save-is-only-ever-written-from-that-profiles-own-session)
for a confirmed move of one game's saves. The panel asks for both players and confirmation.
The CLI requires `--confirm`. Session backups still always go to the on-disk owner.

A move replaces the destination's current save so slots or settings from two players cannot mix.
Each profile keeps its own history. A new commit records the transfer and the source's fresh
start together. See [the move tests](../tests/test_move_saves.py).

## 2026-11-29: Paraglide JS for translations

The owner asked for Portuguese when Steam is in Portuguese, and suggested Paraglide. It compiles
messages to typed functions (a missing parameter is a type error), supports plurals, and keeps
translations in plain JSON per locale. The `globalVariable` strategy fits a plugin inside Steam's
client, which has no URL or cookie to carry a locale. Adds ~140 KB to the bundle.

## 2026-11-29: Profile pictures from the Points Shop catalogue

The owner wants pictures from "the same database as the Steam avatars from the store". The Points
Shop's animated avatars are served by a public, keyless Steam web API with images on Steam's CDN.
The API ignores search terms, so the catalogue is cached and searched locally. Only Steam CDN URLs
are accepted, so a profile can't point the UI at an arbitrary address.

## 2026-11-28: The vault can live in a synced folder; working state stays local

On the owner's machine the vault is `~/Documents/synced/saves`, inside a Syncthing folder, so every
profile's saves have a copy off the machine. Only the vault moves: `state.json`, the lock, the
quarantine and session baselines are per-machine working state, and syncing a lock file or
half-written state between machines would cause more harm than it saves. The vault alone is enough
to recover saves: `<app id>/roots.json` maps each folder back to its live path, and every commit
names the game and profile.

Syncthing and git get along when one machine writes the repository. If another device also syncs
this folder read-write and something there changes it, Syncthing can drop `.sync-conflict` files
inside `.git`. **Consider** making the other devices' copy receive-only, or `hotseat set-vault` on
each machine to its own subfolder, if a second machine ever runs Hotseat.

## 2026-11-28: First-launch setup, asked until the game is set up

The owner wants setup before a game opens, whenever the game isn't set up yet. (Updated
2026-11-29: the first version asked once and stored a close or skip as `skipped` forever, so a
game closed out of setup by accident was never asked again.) Setup is now stored per game as
`new`, `done` or `ignored`; only an explicit "never for this game" stops the prompt, and older
`skipped` games read as `new`. Setup flows into the normal launch: one "who's playing?" picker,
whose answer also owns the saves on disk, then the swap, then the game. A global toggle turns
the prompt off.

## 2026-11-28: Agents spawned as t3code spawns them

t3code runs the same CLIs and has solved their lifecycle: per-agent process groups killed as a
whole, binary resolution with an override, and each agent's own permission mechanism for
read-only work. Antigravity has no headless one-shot mode, so it's driven over ACP as t3code does;
answering permission requests ourselves makes read-only a protocol guarantee rather than a request
in the prompt. A one-shot call (not t3code's long-lived sessions) fits a search that runs once per
game.

## 2026-11-28: The agent prompt lives in its own file

`prompts/find_saves.md` is reviewed and edited like documentation, not as a string in code. It asks
for one strict JSON object; Claude and Codex also get the matching JSON schema, which their CLIs
enforce.

## 2026-11-28: Git for history

The vault is a plain git repo driven through the `git` binary (present on SteamOS). It gives a
restore point per session, deduplicates unchanged files, and is inspectable with normal tools.
Large binary saves make the repo grow; **Consider** `git gc` on a schedule, or restic, if a vault
passes a few GB.

## 2026-11-28: Intercept Play in the frontend, wrapper optional

The owner wants the picker before the game starts, in Steam's own UI. The frontend cancels the
launch and restarts it after the swap. A launch-options wrapper alone can't show Steam UI, and
the lifetime notification fires after the game has started, too late to swap.

## 2026-11-28: Profiles swap per game at launch, not all at once

Switching the profile in the panel only sets who plays next. Saves move when a game launches. A
global switch would touch every managed game and fail on any that's running.

## 2026-11-28: Data under ~/.local/share/hotseat

Not Decky's plugin data folder: the CLI wrapper runs outside Decky and must find the same state,
and uninstalling the plugin must not delete anyone's saves.

## 2026-11-28: Zod in the frontend bundle

Required by the RPC validation rule. It adds ~250 KB to `dist/index.js`. **Consider** `zod/mini`
if load time in Steam's UI becomes noticeable.

## 2026-11-29: File patterns per save folder, gitignore syntax

Some games keep saves loose in their install folder (Captain Claw's `CLAW.USR` sits next to
`CLAW.exe` among 14,000 game files), so a folder-only model would back up and swap the whole
game. Each root can carry an ordered pattern list that selects files, gitignore syntax read as
"keep": `!` deselects, the last match wins, and a leading `!` starts from "everything", which
covers both "only these files" and "all but these" in one syntax people already know. Matching is
case-blind, as Wine's file lookup is. Patterns are written by the stdlib matcher in
`hotseat.selection` (no `pathspec` dependency, per the stdlib-only rule). Unfiltered roots keep
the original whole-folder swap; filtered roots use a file-level path with the same
quarantine-first order, so S1, S3 and S4 hold for both (`tests/test_filtered_roots.py`).
