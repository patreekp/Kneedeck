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

`packaging/Dockerfile`, built from the repository root: `docker build -f packaging/Dockerfile -t kneedeck .`.
[`packaging/docker-compose.example.yml`](../../packaging/docker-compose.example.yml) uses the published image; its
commented `build:` block builds from a copy of the repository in `./src` instead. Host network so that the Android
app finds the server; data in `./data`.

## Android app

```sh
sh android/build.sh        # Git Bash or Linux; Android SDK (build-tools 34+, platform android-33) and a JDK 11+
adb install -r android/Kneedeck.apk
```

Signed with a local debug key (`android/kneedeck-debug.keystore`, never committed). With `KNEEDECK_KEYSTORE`,
`KNEEDECK_KEYSTORE_PASS`, `KNEEDECK_KEY_ALIAS` (default `kneedeck`) and `KNEEDECK_KEY_PASS` (default: the keystore
password) set, it signs with that key instead. An APK signed with one key cannot be updated by one signed with another:
going from a debug build to a release build means uninstalling the app first.
Icons: `python packaging/make_icon.py`.

## Releases

`.github/workflows/release.yml` runs when a tag `v*` is pushed. It checks that the tag matches the version in
`pyproject.toml`, `kneedeck/__init__.py` and `android/AndroidManifest.xml` (`versionName`), runs the tests, then
builds the Windows zip, the signed APK and the Docker image (`ghcr.io/<owner>/kneedeck`, amd64 + arm64, tags
`<version>` and `latest`), and creates the GitHub release with the files.

A tag with a suffix (`v0.1.0-beta`, `v0.2.0-rc1`) makes a pre-release: the code keeps the plain version (`0.1.0`),
and neither the `latest` image nor the "Latest" release moves to it.

A new version:

1. Set the version in the three files; increase `android:versionCode` by one (Android refuses an update whose code is
   not higher).
2. Commit, then `git tag v0.0.2` and `git push origin main v0.0.2`.

Repository secrets for the APK (Settings → Secrets and variables → Actions):

| Secret | Value |
|---|---|
| `ANDROID_KEYSTORE_B64` | the release keystore, base64 encoded |
| `ANDROID_KEYSTORE_PASS` | its password |
| `ANDROID_KEY_ALIAS` | the key alias (`kneedeck` if left empty) |
| `ANDROID_KEY_PASS` | the key password, if different from the keystore password |

Without the keystore secret the workflow stops before publishing anything. Keep a copy of the keystore and its
password outside the repository and outside GitHub: without them no future version can update installed apps.

## Conventions

- The client is plain JavaScript for old WebViews: the configuration page is ES5; no build step.
- Every user-visible text goes through `t()` and has an Italian translation in `web/i18n/it.json`.
- Rules must work with any data source: a source-specific hint (e.g. Little Navmap's logbook fields) may only add
  precision to a generic rule.
- User data never goes in the repository (`.gitignore`): checklists of real aircraft, logbooks, plans.
