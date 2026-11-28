# Decisions

Newest first. Each records what was decided, why, and what would change it.

## 2026-11-28: First-launch setup, asked once per game

The owner wants setup to happen the first time a game is opened, and only then. The answer is
stored per game (`setup`: `done` or `skipped`), so skipping is respected forever; the panel can
still set a game up later. A global toggle turns the prompt off.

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
