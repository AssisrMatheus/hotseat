# Decisions

Newest first. Each records what was decided, why, and what would change it.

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
