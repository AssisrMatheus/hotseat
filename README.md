# Hotseat

A [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader) plugin for people who share one
Steam account on one machine. Press Play and Hotseat asks **who's playing**, puts that person's
saves in place, and backs up when the game closes. Every session is kept in a local history, so
any save can be rolled back.

- Save folders are found with [Ludusavi](https://github.com/mtkennerly/ludusavi), by watching
  which files a session changes, or by asking a local AI agent (Claude Code or Codex) to look them
  up. You confirm every folder before Hotseat touches it.
- Nothing leaves the machine. Turn off Steam Cloud for the games you manage.

Status: V1 draft, untested on hardware. See [`docs/architecture.md`](docs/architecture.md) for
how it works and its limits, and [`docs/development.md`](docs/development.md) to try it.
