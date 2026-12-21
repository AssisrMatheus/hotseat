# Development

## Checks

`pnpm check` runs lint, the Prettier check, the type check, the TS tests (Node's runner) and the
Python tests. Run the Python tests on Decky's interpreter version too:

```bash
uv run --no-project --python 3.11 python -m unittest discover -s tests -t .
```

## Upgrading to Decky 4

Use this build with [Decky 4](https://github.com/SteamDeckHomebrew/decky-loader/releases/tag/v4.0.0)
and Steam's ES module client. The [UI 5 migration](https://github.com/SteamDeckHomebrew/decky-frontend-lib/blob/main/CHANGELOG.md)
dropped the older webpack client. For a machine still using that client, upgrade Steam and Decky
together before installing this build.

Hotseat follows [Decky 4's frontend dependencies](https://github.com/SteamDeckHomebrew/decky-loader/blob/v4.0.0/frontend/package.json)
for panel and module discovery. Keep `api_version` at 1 in the plugin manifest. The frontend
connection version is negotiated by `@decky/api`. Reinstalling the plugin leaves the existing
state and vault in place. No save conversion or folder setup is needed for an upgrade.

After upgrading, check that the panel opens, the avatar picker opens and returns, and the
launch picker and exit backup still work with a test game.

## Try it on this machine

```bash
pnpm deploy:local    # builds, copies into ~/homebrew/plugins/Hotseat (sudo), restarts Decky
```

Backend logs: `~/homebrew/logs/Hotseat/`. Frontend logs: Steam's CEF debugger
(`http://localhost:8080` with "Allow Remote CEF Debugging" on in Decky's developer settings).

## Without the UI

```bash
bin/hotseat status
bin/hotseat discover <app_id> ludusavi
bin/hotseat manage <app_id> <path>... --owner <profile_id>
bin/hotseat history <app_id> <profile_id>
bin/hotseat move-saves <app_id> <source_profile_id> <target_profile_id> --confirm
```

`bin/hotseat` uses the real state under `~/.local/share/hotseat/`. Set `HOME` to a scratch folder
to experiment without touching it.

## Checking on a real game, first time

1. Turn off Steam Cloud for the game.
2. Add a second profile in the panel.
3. Open the game's page, open Hotseat, find and **Use** its save folder; pick yourself as owner.
4. Press Play: pick the second profile; the game should start with no save.
5. Quit, press Play again, pick yourself: your save should be back.
6. In **Restore points**, both profiles have entries.
