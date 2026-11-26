# Development

## Run from source

```sh
python -m venv .venv
.venv\Scripts\activate             # Windows   (Linux / macOS: source .venv/bin/activate)
pip install -e .[dev]
kneedeck server                    # http://localhost:7520   (--data <folder>, --port, --no-discovery)
```

Without `--data` the data folder is `KNEEDECK_DATA`, else the platform default (`%LOCALAPPDATA%\Kneedeck`).

## Demo data

```sh
python scripts/demo_data.py demo-data     # downloads OurAirports (public domain, ~15 MB)
kneedeck server --data demo-data
```

A made-up tour "Mediterranean Hop" (ten legs, five flown with tracks recorded by Kneedeck), a direct plan for the next
leg, the example checklists and profiles. The screenshots in `docs/img/` come from it.

## Tests and lint

```sh
pytest                  # the whole suite; also parses every client script with `node --check` when Node is installed
ruff check kneedeck tests
```

Tests build their own data folders and a small fake Little Navmap database (`tests/conftest.py`); they never read the
developer's Little Navmap, settings or secrets.

## Windows app

```sh
pip install -e .[build]
python packaging/build_exe.py      # -> dist/Kneedeck/ : Kneedeck.exe and Kneedeck Agent.exe (no Python needed)
```

PyInstaller, one-folder build. `Kneedeck.exe` = server + tray icon; `Kneedeck Agent.exe` = the agent with its tray.

## Docker

`packaging/Dockerfile` and [`packaging/docker-compose.example.yml`](../../packaging/docker-compose.example.yml):
the repository in `./src`, then `docker compose up -d --build`. Host network so that the Android app finds the
server; data in `./data`.

## Android app

```sh
sh android/build.sh        # Git Bash or Linux; Android SDK (build-tools 34+, platform android-33) and a JDK 11+
adb install -r android/Kneedeck.apk
```

Signed with a local debug key (`android/kneedeck-debug.keystore`, never committed); releases will use a private key.
Icons: `python packaging/make_icon.py`.

## Conventions

- The client is plain JavaScript for old WebViews: the configuration page is ES5; no build step.
- Every user-visible text goes through `t()` and has an Italian translation in `web/i18n/it.json`.
- Rules must work with any data source: a source-specific hint (e.g. Little Navmap's logbook fields) may only add
  precision to a generic rule.
- User data never goes in the repository (`.gitignore`): checklists of real aircraft, logbooks, plans.
