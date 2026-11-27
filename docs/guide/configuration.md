# Configuration

Everything is set in the **configuration page**, `/config` on the server (the tray menu, the round button in the
Android app, or `http://<server>:7520/config`). Changes apply to every tablet.

## Sections

| Section | What you set |
|---|---|
| **General** | Language (English, Italiano), theme (dark / light), units: weight, fuel, pressure, altitude, distance, speed, temperature; the vertical profile's terrain margin and safe level corridor. |
| **Connect a tablet** | The server's addresses with a QR code each, and the data folder. |
| **Data sources** | Navdata (Little Navmap, OurAirports), flight plans (folders, uploaded / written), charts (folders, amdbgen), weather, map backgrounds, terrain (GLOBE files, Open-Meteo). Switch each on or off, order them with the arrows (the first that has the data answers), their settings, their health, actions such as *Download*. |
| **Sync** | Files received from the simulator PC, the agent's last contact, *Sync now*, manual upload, the three ways explained (agent, shared folder, upload). |
| **Modules** | Switches for Live, Logbook, Tour, Checklists, Kneeboard and their settings: Live replay; Tour export folder and *Progress from* (Little Navmap, Kneedeck or both). |
| **Content** | Checklists (editor, import from PDF), aircraft profiles, packages: see [Checklists and aircraft](checklists-and-aircraft.md). |
| **Security** | An optional PIN (at least 4 digits) for this page and for every change made from a tablet; the flying pages stay open. |

## The data folder

Code and your data are kept apart: updates never touch your data, and a backup is a copy of one folder.

| Install | Data folder |
|---|---|
| Windows app | `%LOCALAPPDATA%\Kneedeck` |
| Docker | the `/data` volume (`./data` next to `docker-compose.yml`) |
| From source | `KNEEDECK_DATA`, or `--data <folder>` |

What is inside: [Data formats → the data folder](../reference/data-formats.md#the-data-folder).

## Settings files and environment variables

`config.yaml` (in the data folder) holds the settings, written by the configuration page. Secrets (API keys, the PIN
hash) go to `.env` in the same folder. **Environment variables override `.env`, which overrides `config.yaml`**;
a value set by an environment variable is shown as locked in the page. See [`.env.example`](../../.env.example).

| Variable | Use |
|---|---|
| `KNEEDECK_HOST`, `KNEEDECK_PORT` | address and port (default `0.0.0.0:7520`; the next free port is used if busy) |
| `KNEEDECK_DATA` | data folder |
| `KNEEDECK_PIN_HASH` | the PIN (hash written by the configuration page) |
| `CARTO_API_KEY` | CARTO map backgrounds |
| `KNEEDECK_DISCOVERY=0` | do not answer LAN discovery (UDP 47520) |
| `KNEEDECK_NO_BROWSER=1` | the Windows app does not open the browser on first start |
| `KNEEDECK_SIMCONNECT_DLL` | path of `SimConnect.dll` |
| `KNEEDECK_AMDBGEN` | path of `amdbgen.exe` |
| `KNEEDECK_AGENT_PIN` | the server's PIN, for the agent |
