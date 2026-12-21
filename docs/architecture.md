# Architecture

## The pieces

```
Steam client (CEF)                     Decky backend (Python, runs as the user)
┌───────────────────────────┐  RPC   ┌──────────────────────────────┐
│ src/lifecycle.ts          │ ─────▶ │ main.py  (transport adapter) │
│  Play pressed → picker    │        └──────────────┬───────────────┘
│  game exited → backup     │                       │
│ src/components/Panel.tsx  │                       ▼
└───────────────────────────┘        py_modules/hotseat/  (core, stdlib only)
                                       engine.py   operations, one lock each
bin/hotseat (CLI, launch wrapper) ───▶ swap.py     quarantine + copy + verify + put back
                                       vault.py    git repo of every profile's saves
                                       discovery.py Ludusavi / session diff / agent
                                       agents.py   headless read-only agents, process groups
                                       context.py  where a game lives (install, prefixes)
                                       prompts/    the agent's save-finding prompt
                                       roots.py    which folders may be save roots
                                       steam.py    libraries, prefixes, userdata
                                       running.py  is the game running (/proc)
```

## Where state lives

Hotseat's working state is under `~/.local/share/hotseat/`, shared by the backend and the CLI, and
kept when the plugin is uninstalled. The vault defaults to `vault/` there, but its location is a
per-machine setting (`settings.vault_dir`; `hotseat set-vault <path>`, or the panel), so it can sit
in a synced folder. Moving it copies the whole repository, verifies it, then removes the old copy.
No save root may overlap the data folder or the vault, and session scans skip both.

| Path                           | What                                                                                            |
| ------------------------------ | ----------------------------------------------------------------------------------------------- |
| `state.json` (+ `.bak`)        | Profiles, who plays next, managed games, their roots and candidates, who owns the files on disk |
| `lock`                         | `flock` target; every operation holds it                                                        |
| `vault/`                       | Git repo: `<app_id>/<profile_id>/<root_key>/…`, `<app_id>/roots.json`                           |
| `quarantine/<app_id>/<stamp>/` | Live folders a swap replaced; the last 3 per game are kept                                      |
| `baselines/<app_id>.json`      | File stamps recorded for a session diff                                                         |

## The launch flow

0. **Setup, while the game isn't set up.** If the game isn't managed and its `setup` is `new` (or
   Hotseat has never seen it), the launch is cancelled and the setup runs
   (`FirstLaunchSetup.tsx`): the frontend sends what Steam knows about the game (`gameDetails.ts`),
   the backend builds its context and searches (`find_saves`), and the player picks folders. Then
   the flow goes on to step 2: the picked player owns the saves on disk (`confirm_roots` sets
   `setup` to `done`), so step 3 only takes the first backup. "Play without setting up" and "watch
   this session" start the game untouched and leave `setup` at `new`, so it's asked again next
   launch; "never for this game" sets it to `ignored`. Closing the setup cancels the launch. A
   panel toggle turns this step off. Once a game is `done`, launches skip straight to step 1.
1. **Play pressed.** `RegisterForGameActionStart` fires with action `LaunchApp`. If the game is
   managed (decided synchronously from the cached overview, `src/launchPolicy.ts`), the launch is
   cancelled with `CancelGameAction` before anything is awaited.
2. **Who's playing?** The full-screen picker (`ProfilePicker.tsx`) shows one tile per profile and
   marks whose saves are on disk. With one profile, it's skipped.
3. **`prepare_launch`.** The backend commits the live files under their current owner and checks
   them (S1), then, if the picked profile differs, swaps (`swap.py`).
4. **Start.** The frontend grants a one-time pass and calls `RunGame`; the pass lets that launch
   through the interceptor. If step 3 failed, the game is not started.
5. **Exit.** `RegisterForAppLifetimeNotifications` reports `bRunning: false`. The backend waits for
   the game's processes to leave /proc, then commits the session under the on-disk owner (S6).

The launch wrapper (`bin/hotseat run -- %command%` in a game's launch options) repeats steps 3 and
5 around the real command. It's optional, and covers launches the frontend never sees (desktop
mode, Decky not loaded). When the frontend already swapped, its step 3 finds nothing to do.

## Save folders and file patterns

A managed game has one or more save roots (`roots`) and, per root, an optional list of
gitignore-style patterns (`filters`; syntax in `py_modules/hotseat/selection.py`). A root with
no patterns is whole: the vault stores all of it and a swap moves the whole folder into
quarantine. A root with patterns is filtered: the vault stores only the matching files, and a swap
moves, copies and verifies only those, one file at a time, never touching anything else in the
folder. Patterns let Hotseat manage games that write saves next to their executable, inside the
install folder. `confirm_roots` refuses a whole root that contains the game's executable or
install folder, since swapping it would move the game itself on every launch. Patterns are written by
the source, never by the player: the agent returns them (`include`), and for Ludusavi and the
session watch Hotseat names the exact files they found in a game folder. A game folder without
patterns is never offered as a candidate. Setup shows a candidate's patterns read-only ("Only
these files: …"); the CLI's `hotseat manage --include` is the manual override.

## Moving saves between profiles

A [confirmed move](decisions.md#2026-12-21-explicit-save-transfers-between-profiles) holds the
state lock and requires the game to be closed. If either player owns the live files, Hotseat
takes a verified snapshot under that owner. An offline player's current vault copy already has a
restore point. Hotseat refuses an empty source and applies the current roots and filters when
copying into the destination.

When the source owns the live files, only the on-disk owner changes. When the recipient owns
them, the usual quarantine swap installs the incoming files. A third player's live files stay in
place. The vault keeps the previous trees through this handoff so it can undo a failed swap or
ownership change by appending a reversal.

## Discovery

Sources only add candidates; the owner confirms a folder with **Use**, which also asks whose saves
are on disk right now (S3). **Parent** widens a candidate one level when a source picked too deep a
folder. `roots.py` rejects shared folders (a prefix's `AppData`, `Documents`, `~/.config`, Steam's
own folders) for every source.

| Source       | How                                                                                                                                           | Notes                                                                                                                 |
| ------------ | --------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------- |
| Ludusavi     | `ludusavi find --api --steam-id`, then `backup --preview --api` for the files                                                                 | Needs Ludusavi (Flatpak or PATH). See its [CLI docs](https://github.com/mtkennerly/ludusavi/blob/master/docs/cli.md). |
| Session diff | File stamps under the prefix's user folder, Steam Cloud's folder and `~/.local/share`, `~/.config`, `~/Documents`, before and after a session | Noise (shader caches, temp, logs) is filtered.                                                                        |
| Agent        | See _Agents_ below                                                                                                                            | No write access (S7). Only existing paths are kept.                                                                   |

The first-launch search (`Engine.find_saves`) tries one source, then the next only if nothing was
found: Ludusavi then the agent for Steam games; the agent then Ludusavi (by title) for non-Steam
games.

## Non-Steam games

Steam reports a shortcut's id as an unsigned or signed 32-bit app id, or as its 64-bit game id
(`app id << 32 | 0x02000000`). Both sides normalise to the unsigned app id (`steamApps.ts`,
`hotseat.steam.normalize_app_id`); `RunGame` gets the 64-bit id, and the running check matches
`SteamGameId` against it.

A shortcut's context (`context.py`) comes from Steam's app details (target, start folder, launch
options, compatibility tool). Prefixes are found from `compatdata/<app id>`, a `drive_c` the target
sits inside, and `WINEPREFIX=` in the launch options. Other launchers' folders (Heroic, Lutris,
Bottles, NonSteamLaunchers) are listed for the agent, which reads their configs. A game's install
folder and prefixes may be outside home, so they are allowed as save-root bases for that game, and
`roots.py` rejects the shared folders of any prefix, not just Steam's.

## Agents

`agents.py` runs one headless agent per search. The spawning follows t3code
(<https://github.com/pingdotgg/t3code>, `apps/server`), which drives the same CLIs:

| Agent       | How                                                                                                         | Read-only by                                                                                                                                                    |
| ----------- | ----------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Claude Code | `claude -p` with `--output-format json`, `--json-schema`, `--strict-mcp-config`, `--no-session-persistence` | `--tools WebSearch,WebFetch,Read,Glob,Grep`: no tool that writes                                                                                                |
| Codex       | `codex --search exec --output-schema … --output-last-message …`                                             | `--sandbox read-only`                                                                                                                                           |
| Antigravity | `agy acp`, driven over [ACP](https://agentclientprotocol.com) (JSON-RPC on stdio)                           | Hotseat answers each `session/request_permission`: `read`/`search`/`fetch`/`think` allowed once, everything else rejected; no fs or terminal capability offered |

- Each agent runs in its own process group (`start_new_session`), and the group is killed when the
  agent exits, times out (10 minutes) or is cancelled, so helpers it started don't linger. The
  first-launch screen's _Skip_ cancels through `cancel_search`; unloading the plugin cancels every
  search.
- Binaries resolve from `settings.agent_binaries` (an override per agent), then PATH, then
  user-level folders (`~/.local/bin`, …), which Decky's PATH lacks.
- The environment is rebuilt: HOME, a PATH reaching user installs, locale, and the agents' own
  config variables; nothing else from Decky.
- The prompt is `py_modules/hotseat/prompts/find_saves.md`, filled with the game's context as JSON
  and a listing of the prefix's user folder. It says what Hotseat does and why precision matters,
  gives the facts, a procedure (identify the game, search PCGamingWiki and others, map Windows
  paths into the prefix, check the disk, pick the narrowest folder), read-only rules, the folders
  never to report, and the exact JSON reply. `bin/hotseat prompt <app_id>` prints it for a game.
- The reply is parsed leniently (bare JSON, inside prose or a fence, or inside Claude's envelope)
  but shaped strictly: unknown kinds and confidences are downgraded, text is truncated, and every
  path still goes through `roots.py`.

## Profiles and pictures

A profile has a name, a colour and an optional picture: an image URL from Steam's Points Shop
avatar catalogue (`avatars.py`; the backend refuses any other URL). The picture is picked on a
full-screen page (`AvatarPickerPage.tsx`, route `/hotseat/avatar/:profileId`) shaped like
SteamGridDB's asset picker: toolbar with search, a grid of focusable tiles, more loaded as it
scrolls. The catalogue is fetched once a week and searched locally, installed games first.

## Steam Cloud

Steam Cloud keeps one save per account, so it must be off for managed games. The first-launch
setup asks (on by default) and turns it off with Steam's own toggle when the player confirms
folders or watches a session; the panel shows the state of a managed game and offers the same
switch (`src/cloud.ts`).

## Localization

Paraglide JS compiles `messages/<locale>.json` (inlang message format) into typed functions in
`src/paraglide/`. The locale is Steam's client language: `brazilian` and `portuguese` map to
`pt-BR`, anything else to `en`. The agent is told to write its notes in that language too.

## Generated files

| File             | Generated from                   | Committed                 | Why                                         |
| ---------------- | -------------------------------- | ------------------------- | ------------------------------------------- |
| `src/paraglide/` | `messages/*.json` by `pnpm i18n` | No (its own `.gitignore`) | Rebuilt by build, lint, typecheck and tests |
| `dist/`          | `src/` by `pnpm build`           | No                        | The bundle Decky loads                      |
| `pnpm-lock.yaml` | `package.json`                   | Yes                       | Reproducible installs                       |

## RPC

`src/api.ts` lists every route; `src/schemas.ts` holds the reply shapes. A reply is
`{ ok: true, … }` or `{ error, message }`. Adding a route means: a method on `Engine`, a method on
`Plugin` in `main.py`, a schema, and an entry in `api`.

## Known limits (V1)

- The game-action API is undocumented. If Steam changes it, interception stops and launches pass
  through untouched; saves stay safe because nothing is swapped, and the session is still backed
  up on exit under the on-disk owner.
- Registry-stored saves (in the prefix's `user.reg`) aren't swapped.
- Steam Cloud must be off for managed games; the panel says so but can't change it.
- The ACP client is tested against a fake `agy`; the real Antigravity CLI wasn't installed when it
  was written.
