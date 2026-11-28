# Hotseat

A [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader) plugin for people who share one
Steam account on one machine. Press Play and Hotseat asks **who's playing**, puts that person's
saves in place, and backs up when the game closes. Every session is kept in a local history, so
any save can be rolled back.

- The first time you play a game Hotseat doesn't know (Steam or non-Steam), it finds where the
  game saves: with [Ludusavi](https://github.com/mtkennerly/ludusavi), or by asking a local AI
  agent (Claude Code, Codex or Antigravity, read-only) that reads the game's folders and searches
  the web. You confirm every folder before Hotseat touches it, and it only asks once per game.
- Nothing leaves the machine. Turn off Steam Cloud for the games you manage.

Status: V1 draft, untested on hardware. See [`docs/architecture.md`](docs/architecture.md) for
how it works and its limits, and [`docs/development.md`](docs/development.md) to try it.
