# Architecture

```
 simulator PC                                   home server (or the same PC)                 tablets
┌──────────────────────────┐   files, position  ┌──────────────────────────────────┐  HTTP   ┌─────────────┐
│ MSFS ── SimConnect       │ ─────────────────▶ │ kneedeck server (FastAPI)         │ ◀─────▶ │ browser or  │
│ Little Navmap (db, log)  │   chart results    │  providers · modules · JSON API   │  SSE    │ Android app │
│ Kneedeck Agent (tray)    │ ◀───────────────── │  web client · /config             │ ──────▶ │             │
│ amdbgen                  │   chart jobs       │  data folder                      │         └─────────────┘
└──────────────────────────┘                    └──────────────────────────────────┘
```

With everything on one PC, the server does the agent's job itself (reads Little Navmap, SimConnect, runs amdbgen).

## Server

`kneedeck` (Python 3.11+, FastAPI + uvicorn). One package, three commands: `kneedeck server`, `kneedeck tray`
(server + system-tray icon, the Windows `.exe`), `kneedeck agent`.

- **Providers** (`kneedeck/providers/<kind>/`): interchangeable data sources of a kind, each with its settings
  (schema → form in `/config`), health, capabilities and actions. Several of a kind can be on: they are asked in the
  order set in `/config` and the first with the data answers.

  | Kind | Providers |
  |---|---|
  | navdata | Little Navmap (simulator database), OurAirports (real world) |
  | plans | plan folders (Little Navmap, MSFS), local (uploaded / written) |
  | charts | PDF folders, amdbgen |
  | weather | aviationweather.gov |
  | tiles | OpenStreetMap, CARTO |
  | terrain | GLOBE tiles (NOAA), Open-Meteo elevation |

- **Modules** (`kneedeck/modules/`): features that can be switched off; when off, their pages, API and background
  jobs do not exist. Live (hub, replay), Logbook (recorder, history), Tour (tours, imports, exports), Checklists
  (store, PDF import), Kneeboard.
- **Core** (`kneedeck/core/`): plan model and parsers (`.lnmpln`, `.pln`), airport model, geodesy, magnetic variation
  (WMM), aircraft profiles.
- **API** (`kneedeck/api_*.py`): one router per area, see [HTTP API](api.md). Writes are behind the optional PIN.
- **Background**: the tour auto-export (every 30 s or when kicked), the logbook ticker (closes a flight whose data
  stopped), LAN discovery responder (UDP 47520).

## Client

`kneedeck/web/`: plain JavaScript, no build step, so it runs on old Android WebViews. The tablet app
(`web/app/*.js`: one file per page plus `core.js` and `main.js` for routing and events) and the configuration page
(`web/js/config.js`, ES5). Texts through `t()` with `web/i18n/en.json` and `it.json`. Leaflet for the map (canvas
renderer, no animations). Live data by Server-Sent Events.

## Agent

`kneedeck/agent/`: discovery of the server, sync of files that changed (SQLite backup API for consistent copies of
Little Navmap's databases while it runs), SimConnect through `ctypes` (no extra package), amdbgen jobs, tray menu.

## Android app

`android/`: a small Java shell (no Gradle: `build.sh` with aapt2 / javac / d8): full-screen WebView, screen kept on,
native PDF viewer with pinch zoom that works on old tablets, LAN discovery, file picker for uploads.

## Data

Everything in one data folder, separate from the code: see [Data formats](data-formats.md). Design notes and the
history of each phase: [DESIGN.md](../DESIGN.md).
