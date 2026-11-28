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
                                       roots.py    which folders may be save roots
                                       steam.py    libraries, prefixes, userdata
                                       running.py  is the game running (/proc)
```

## Where state lives

Everything is under `~/.local/share/hotseat/`, shared by the backend and the CLI, and kept when the
plugin is uninstalled.

| Path                           | What                                                                                            |
| ------------------------------ | ----------------------------------------------------------------------------------------------- |
| `state.json` (+ `.bak`)        | Profiles, who plays next, managed games, their roots and candidates, who owns the files on disk |
| `lock`                         | `flock` target; every operation holds it                                                        |
| `vault/`                       | Git repo: `<app_id>/<profile_id>/<root_key>/…`, `<app_id>/roots.json`                           |
| `quarantine/<app_id>/<stamp>/` | Live folders a swap replaced; the last 3 per game are kept                                      |
| `baselines/<app_id>.json`      | File stamps recorded for a session diff                                                         |

## The launch flow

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

## Discovery

Sources only add candidates; the owner confirms a folder with **Use**, which also asks whose saves
are on disk right now (S3). **Parent** widens a candidate one level when a source picked too deep a
folder. `roots.py` rejects shared folders (a prefix's `AppData`, `Documents`, `~/.config`, Steam's
own folders) for every source.

| Source       | How                                                                                                                                           | Notes                                                                                                                 |
| ------------ | --------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------- |
| Ludusavi     | `ludusavi find --api --steam-id`, then `backup --preview --api` for the files                                                                 | Needs Ludusavi (Flatpak or PATH). See its [CLI docs](https://github.com/mtkennerly/ludusavi/blob/master/docs/cli.md). |
| Session diff | File stamps under the prefix's user folder, Steam Cloud's folder and `~/.local/share`, `~/.config`, `~/Documents`, before and after a session | Noise (shader caches, temp, logs) is filtered.                                                                        |
| Agent        | `claude -p` with `--tools WebSearch,WebFetch,Read,Glob,Grep` and a JSON schema, or `codex --search exec --sandbox read-only`                  | No write tools (S7). Only existing paths are kept.                                                                    |

## RPC

`src/api.ts` lists every route; `src/schemas.ts` holds the reply shapes. A reply is
`{ ok: true, … }` or `{ error, message }`. Adding a route means: a method on `Engine`, a method on
`Plugin` in `main.py`, a schema, and an entry in `api`.

## Known limits (V1)

- Steam apps only. Non-Steam shortcuts launch through a 64-bit game id; not handled yet.
- The game-action API is undocumented. If Steam changes it, interception stops and launches pass
  through untouched; saves stay safe because nothing is swapped, and the session is still backed
  up on exit under the on-disk owner.
- Registry-stored saves (in the prefix's `user.reg`) aren't swapped.
- Steam Cloud must be off for managed games; the panel says so but can't change it.
