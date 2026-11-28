# Development

## Checks

`pnpm check` runs lint, the Prettier check, the type check, the TS tests (Node's runner) and the
Python tests. Run the Python tests on Decky's interpreter version too:

```bash
uv run --no-project --python 3.11 python -m unittest discover -s tests -t .
```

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
