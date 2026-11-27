# Kneedeck: design

How Kneedeck is built and why. For using it, see the [user guide](index.md); for what is done and planned, the
[roadmap](roadmap.md).

## 1. Goals

Kneedeck is an electronic flight bag for flight simulators. A server runs on the simulator PC or on a home server;
tablets open it in a browser or in a small Android app. It shows the flight plan of the day (the centre of the app),
airports, charts, a moving map, checklists, a kneeboard, quick tools, and optionally the live aircraft, a logbook and
long tours.

In order of priority:

1. **Run well on old hardware.** The client must work on old Android WebViews.
2. **Easy install.** A Windows build started with a double-click; Docker for home servers.
3. **Useful with nothing configured, better with each source added.** Every integration is optional: if one is off or
   broken, nothing else breaks.
4. **Not tied to one simulator or one tool.** MSFS first, others through adapters. Rules (matching flights to plans or
   tour legs, for example) are generic; data specific to one tool may only add precision.

Not goals for now: a standalone tablet mode without a server; real-world navigation.

## 2. Main decisions

| Topic | Decision |
|---|---|
| Where the server runs | The simulator PC (Windows build) or a home server (Docker). |
| Centre of the app | The flight plan. Tour, logbook and live link are optional modules. |
| Data sources | Provider plugins: Little Navmap's database (optional), OurAirports, more later. |
| Simulator | Adapters; the live link is strictly optional. |
| Client | Browser, plus an optional Android shell for old tablets. |
| Server on another machine | Three ways to feed it: an agent on the simulator PC, a shared folder, upload. |
| Charts | User PDF folders; amdbgen on the simulator PC; online sources (ChartFox) after checking their terms. |
| Stack | Python (FastAPI + uvicorn) server; plain JavaScript client with no build step; YAML settings. |
| Languages | Code and documentation in English; the interface in English and Italian. |
| Secrets | Environment variables or `.env` in the data folder, never in the repository. |
| Magnetic variation | From the data source when it has a current value; otherwise the World Magnetic Model (WMM2025, `pygeomag`). |
| Shared state between tablets | Last write wins (kneeboard, whiteboard). |
| Licence | GPL-3.0-or-later. |

## 3. Architecture

```
                 ┌──────────────────────────── Kneedeck server ────────────────────────────┐
 Tablet(s)       │  web/ (tablet client + configuration page)       HTTP + SSE             │
 browser / app ◀─┼──────────────────────────────────────────────────────────────────────────┤
                 │  core: plan model · airport model · units · aircraft profiles · i18n     │
                 │  config: field schemas · data folder · secrets · health of each provider │
                 │                                                                          │
                 │  providers (each optional, each with a health check):                    │
                 │    navdata:  Little Navmap · OurAirports                                 │
                 │    plans:    plan folders · uploaded / written                           │
                 │    charts:   PDF folders · amdbgen                                       │
                 │    weather:  aviationweather.gov                                         │
                 │    tiles:    OpenStreetMap · CARTO                                       │
                 │    terrain:  GLOBE tiles · online elevation service                      │
                 │                                                                          │
                 │  modules (switches): live · logbook · tour · checklists · kneeboard      │
                 └───────────────▲───────────────────────────────▲──────────────────────────┘
                                 │ files / position / charts     │ shared folder
                     ┌───────────┴───────────┐                   │
                     │ Kneedeck agent        │  (only when the server is not on the simulator PC)
                     │ on the simulator PC   │──────────────────▶ upload
                     └───────────────────────┘
```

### 3.1 One program, three commands

- `kneedeck server`: the server. On the simulator PC it also does the agent's job (Little Navmap files, SimConnect,
  amdbgen) with no sync needed.
- `kneedeck tray`: the server with a system-tray icon (the Windows build).
- `kneedeck agent`: on the simulator PC when the server is elsewhere. It sends files that changed (Little Navmap
  database and logbook, saved plans), relays the live position and makes charts with amdbgen on request.

### 3.2 Providers

A provider is a class implementing a small interface for its kind, plus `id`, name, a settings schema (which drives the
configuration form), `health()` (ok / warning / error with a message), capabilities and actions (e.g. *Download*).
Several providers of a kind can be on, in an order set in the configuration page: the first that has the data answers.
Providers live in the package for now; a public plugin API can follow once the interfaces are stable.

### 3.3 Modules

Features not everyone wants are modules. When a module is off, its pages, API routes and background jobs do not exist.

| Module | Default | Notes |
|---|---|---|
| Plan, airports, charts, map, tools, weather | always on | the core |
| Checklists, kneeboard | on | content is user data |
| Live | off | needs a simulator adapter, local or through the agent |
| Logbook | off | Kneedeck's own recorder, fed by the live link |
| Tour | off | long series of legs, progress from a logbook, exports |

### 3.4 Live link

The adapter produces a normalised state (position, altitude, heading, track, speeds, on ground, aircraft title), sent
to the server once a second (`POST /api/live`) and to the tablets with Server-Sent Events, which old WebViews support.
Uses: the aircraft on the map and on the airport layout, timers, the own logbook. MSFS 2020 through `SimConnect.dll`
called with `ctypes` (no extra package; the DLL is not shipped).

### 3.5 Data folder

Code and user data are separate; updates never touch user data; a backup is a copy of one folder (`%LOCALAPPDATA%\Kneedeck`
on Windows, `/data` in Docker, `KNEEDECK_DATA` or `--data` otherwise). Layout: [data formats](reference/data-formats.md#the-data-folder).

### 3.6 Configuration page

`/config`, generated from the field schemas of the general settings, providers and modules: General, Connect a tablet,
Data sources, Sync, Modules, Content (checklists, aircraft profiles, packages), Security (optional PIN).

### 3.7 Client

Plain JavaScript split per page, no build step (the configuration page is ES5). Same interface in a desktop browser,
an iPad and the Android app. All texts through `t()` with JSON dictionaries. Leaflet for the map with a canvas renderer
and no animations. Pages and checklist sections come back where they were left.

### 3.8 Android app

A small shell: full-screen WebView, screen kept on, a native PDF viewer with pinch zoom that works on old devices, LAN
discovery of the server, a file picker for uploads. Package `com.kneedeck.app`.

### 3.9 Tablet ↔ server discovery

The configuration page and the tray show a QR code of each server address; the app finds servers with a UDP broadcast
on port 47520 (mDNS is a possible addition); typing the address always works.

### 3.10 Security

Meant for the home network: not to be exposed to the internet. An optional PIN (hashed in `.env`) protects the
configuration page, uploads, sync and every write endpoint; the flying pages stay open.

## 4. Repository layout

```
kneedeck/                 Python package
  __main__.py             commands: server, tray, agent
  app.py                  the FastAPI app; api_*.py: one router per area
  config/                 settings, data folder, secrets
  core/                   plan parsers and model, geodesy, magnetic variation, aircraft profiles
  providers/              navdata/ plans/ charts/ weather/ tiles/
  modules/                live/ logbook/ tour/ checklists/ kneeboard/
  agent/                  sync, SimConnect, amdbgen, tray
  web/                    tablet client (app/), configuration page (js/), CSS, i18n, vendor libraries
  examples/               example checklists and aircraft profiles
android/                  Android shell (build.sh, no Gradle)
packaging/                Windows build, Dockerfile, docker-compose example, icons
scripts/                  demo data, generators
tests/                    pytest suite with its own fixtures
docs/                     user guide, reference, design, roadmap
```

## 5. Plans

Plan sources: Little Navmap (`.lnmpln`) and MSFS (`.pln`) files in watched folders, uploads, plans written on the
tablet (departure, arrival, optional waypoints and cruise), and a tour's own plan files. The **active plan** is one
object: in automatic mode the newest plan saved, otherwise the one chosen; every page and tool takes its defaults from it.

## 6. Charts

1. **Folders**: any number of user folders (`<ICAO>/*.pdf`, or file names starting with the ICAO code); categories
   guessed from the file names.
2. **amdbgen** (AMDB Bridge) on the simulator PC: airport diagrams, approach charts and the airport layout (GeoJSON).
   A job queue per airport; the agent (or the server on the simulator PC) takes jobs and sends back the PDFs and the
   layout. The active plan's airports without charts are queued automatically (a setting), others on request.
3. **Online sources** (ChartFox): downloaded by the server so that every tablet and offline use benefit. Only after
   checking the API terms.

Sources that can make or download charts are asked in the order of the Charts list in the configuration page.

## 7. Checklists, aircraft, packages

- Checklists: an open JSON format (chapters → sections → lines of seven kinds), validated by the server; an editor in
  the configuration page; import from PDF (`pdfminer.six`) producing a draft to correct; the original PDF attached.
- Aircraft profiles: performance and identity of an aircraft, picked by keywords in the simulator's aircraft title or
  the plan's aircraft; used by the fuel tool, the kneeboard, the checklists and the runway check.
- Packages (`.kneedeck.json`): a profile with its checklist, without personal data (registration, callsign) or the PDF.
  Only content the author owns or that is freely licensed should be shared: no copies of aircraft manuals.

Formats: [data formats](reference/data-formats.md).

## 8. Flights: plans, tours, logbook

One model for the same flight seen three times: planned (a plan), part of a programme (a tour leg), flown (a logbook
entry). The Flights page shows them as three tabs linked to each other.

- **Logbook sources**: Little Navmap's logbook and Kneedeck's own recorder. The same flight in both (same departure,
  take-off within 20 minutes) can be shown as one row.
- **Flight → plan**, in order: set by hand; the plan active in Kneedeck at block off (recorded); a hint from the
  logbook source when it has one (e.g. the plan file name in Little Navmap's logbook); the newest plan with the same
  departure and arrival saved before the take-off. A plan is flown when a flight is linked to it, or when marked by hand.
- **Tours**: several, at most one active. **A flight belongs to one tour only**: the tour that claims it (made from the
  logbook), else the tour active at its take-off, else a tour created asking to count earlier flights. A leg is flown
  when a flight of its tour goes from its departure to its arrival; a flight that landed elsewhere waits for a decision.
- **Tour imports**: CSV / Excel lists, Google Earth KMZ / KML, flight plans, the logbook; the format is recognised from
  the content.
- **Exports**: Google Earth (tour map, flown tracks) and `logbook.csv`, on request or written to a folder after each flight.

## 9. Map symbology

The conventions of real aeronautical charts (ICAO Annex 4, FAA), as Little Navmap uses them: airports with a tower blue,
without magenta, hollow when the runway is soft; VOR hexagon, VOR-DME hexagon in a square, DME square, VORTAC with tabs,
NDB dotted circle; IFR waypoints open triangles, VFR reporting points filled triangles; airspace classes B / C / D / E in
the FAA colours, prohibited / restricted / danger areas red; the active plan as the magenta line. VFR points are shown
near the route first and all of them only when zoomed in. The legend: [the map](guide/map.md#symbols-and-colours).

## 10. Vertical profile

A side view of the flight: the terrain under the route, the planned altitude, the waypoints and, in flight, the
aircraft. One component used in two places:

- **Flight page**, under the route: the plan as planned.
- **Map**, in a drawer at the bottom that opens and closes: the same profile with the live aircraft and the terrain
  ahead. Touching the profile marks the point on the map and the other way round.

Content, in phases:

1. Terrain along the route; the planned altitude (cruise and the plan's waypoint altitudes); waypoint names; airport
   elevations; the highest terrain of each leg. Where the planned altitude is less than a margin (a setting) above
   the terrain, that part of the line is red.
2. Top of climb and top of descent from the aircraft profile's climb and descent (rate and ground speed; generic values,
   shown as such, when the profile has none): the planned altitude is the lowest of the en-route line, the climb from
   the departure and the descent to the arrival. The airspaces crossed by the route as bands with their lower and
   upper limits, when the navdata source has them (classes A-D and special use; class E-G and ATC sectors would
   cover the whole drawing).
3. With the Live module: the aircraft projected on the route (nearest sample, off route beyond 5 NM), the altitude
   actually flown, its height above the ground (from the simulator when it sends it), the terrain ahead.
4. The safe level of each leg: the highest terrain in a corridor on each side of the track (a setting, 5 NM by
   default) plus the terrain margin, rounded up to 100 ft. Little Navmap computes its safe altitude from the terrain
   too, so this works with any terrain source; the corridor is sampled on a grid of about 1 NM.

**Terrain** is a new provider kind, like the others optional and in an order set in the configuration page:

1. **GLOBE tiles** (NOAA, about 1 km): a local folder. Little Navmap uses the same files for its profile, so its folder
   can be reused; otherwise *Download* fetches them.
2. **An online elevation service** (e.g. OpenTopoData or Open-Meteo, Copernicus data at about 90 m) when no local
   tiles are there. The server samples the route and caches the result per plan, so the profile works offline in flight.

The server returns the sampled profile (`GET /api/profile`); the client only draws it. Without any terrain source the
profile still shows the planned altitude and the airport elevations.

## 11. Packaging and release

- **Windows**: PyInstaller one-folder build with `Kneedeck.exe` (server + tray) and `Kneedeck Agent.exe`.
- **Docker**: image built from `packaging/Dockerfile`, data in a `/data` volume, host network for discovery.
- **Android**: built without Gradle; a release key kept outside the repository.
- **CI**: lint and tests on every push; building the three artifacts on a tag and an update check against releases are
  planned.

## 12. Legal

- Licence: GPL-3.0-or-later.
- Third parties: OpenStreetMap tile usage policy, CARTO terms and attribution, aviationweather.gov, OurAirports (public
  domain), Little Navmap's database (the user's own file, read-only), AMDB Bridge and its data sources, ChartFox and
  SimBrief API terms (to check before using them), `pdfminer.six` (MIT), `pygeomag` (MIT).
- Terrain: GLOBE (NOAA); the terms of the online elevation services (and of Copernicus data) to check before using
  them.
- Disclaimer: for flight simulation only, not for real-world navigation (README, documentation, first start).

## 13. Development phases

| Phase | Content | State |
|---|---|---|
| P0 Repository | Layout, licence, settings files, server skeleton, CI | done |
| P1 Core | Settings and configuration page, provider registry, navdata (Little Navmap, OurAirports), plans, chart folders, weather, map tiles, the tablet client with i18n and units | done |
| P2 Packaging | Windows build with tray and QR code, Docker image, Android app with discovery | done |
| P3 Sync | Server inbox, Sync section, agent (also as a Windows program) | done |
| P4 Live | Live hub and SSE, SimConnect, aircraft on the map and airport layout, own logbook recorder | done |
| P5 Charts | amdbgen jobs (done; to confirm on more setups); ChartFox (on hold: API access and terms) | in progress |
| P6 Tour | Tour module, exports, leg details; several tours; imports from KMZ, plans and the logbook; Volanta on hold (no public format) | done |
| P7 Content | Checklist editor, PDF import, aircraft profiles, packages | done |
| — | Flights page (planning, tour, logbook linked), map symbology, documentation | done |
| P8 SimBrief | SimBrief OFP as a plan source | planned |
| P9 Vertical profile | Terrain providers (GLOBE, online), profile on the Flight page and on the map, TOC / TOD, airspaces, the live aircraft, safe level per leg | done |
| Acceptance | The Windows build on a clean PC (no Python, no Little Navmap): install and fly with a double-click | in progress |
| Later | Standalone tablet mode, X-Plane adapter, plugin API, shared content library, more languages | ideas |
