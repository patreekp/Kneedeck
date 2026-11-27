# Roadmap

What is done, in progress and planned. Architecture and decisions: [DESIGN.md](DESIGN.md).

Status: early access (0.0.x), no public release yet.

## In progress

| | |
|---|---|
| **Final acceptance** | The Windows build on a really clean PC (no Python, no Little Navmap): a new user installs and flies with a double-click. |
| **Charts by amdbgen** | Done; to be confirmed on more simulator setups. |
| **Android app: file picker** | Uploads and PDF import from inside the app; to be confirmed on more devices. |
| **First public release** | Windows zip, signed APK and Docker image built by CI on a version tag, attached to GitHub Releases. |

## Done

**Flying**
- Flight page: route, airports with frequencies, runways and the TWR / uncontrolled tag, ATC sectors along the route.
- Airports: frequencies, runways with wind components, approaches, weather (METAR / TAF), airport layout on the map.
- Charts: PDF folders, charts made by amdbgen on the simulator PC (automatic for the active plan or on request).
- Moving map: ICAO / FAA symbology with a legend, airspaces, VFR points near the route, live aircraft, follow mode,
  "View on the map" for plans, tour legs and flights.
- Tools: runway wind, radial / DME, wind triangle, timers, whiteboard, descent, converter, fuel, density altitude,
  holding entry, calculator.
- Checklists with ticks per section; kneeboard (ATC log) per flight, shared between tablets.
- Vertical profile on the Flight page and on the map: terrain (GLOBE files or Open-Meteo), planned altitude with top
  of climb / descent from the aircraft profile, airspaces crossed, safe level per leg, the live aircraft.

**Flights, tours, logbook**
- Flights view: Planning (next flight, plans flown or not), Tour, Logbook (Little Navmap + Kneedeck, merged), all
  linked to each other.
- Tours: several tours, one active, pause and resume; each flight belongs to one tour; imports from CSV / Excel,
  Google Earth KMZ / KML, flight plans, the logbook; leg details, alternate decisions, Google Earth and CSV exports
  written automatically after each flight.
- Own logbook recorded from the live link (block times, take-off, landing, track, plan used).

**Content**
- Checklist editor in the configuration page, import from PDF, aircraft profiles (picked by aircraft name; fuel tool,
  kneeboard, checklists, short runways), packages to share a profile with its checklist.

**Simulator and data**
- MSFS 2020 live position through SimConnect; replay of a logbook flight.
- Little Navmap (simulator database, logbook) or OurAirports (real world) as data sources, in the order you choose.
- Plans from Little Navmap and MSFS folders, uploaded, or written on the tablet.

**Install and run**
- Windows build with tray icon and QR code; agent for the simulator PC; Docker image; Android app (discovery, PDF
  viewer for old tablets, file picker); configuration page with optional PIN; English and Italian.

## Planned

| | |
|---|---|
| **SimBrief** | The latest OFP as a plan source, like any other (P8). |
| **ChartFox** | Charts downloaded by the server when nothing local exists (P5b). On hold: its API needs a developer account and its terms must be checked first. |
| **Volanta** | Logbook / tour import. On hold until there is an export file to work from (no public format). |
| **Update check** | Tell the user when a newer version is on GitHub Releases (opt-out). |
| **Configuration: about and backup** | Version, logs, a diagnostic bundle, export / import of the settings. |
| **Alternates finder** | Suggest alternates near the destination using the aircraft profile's minimum runway. |

## Later / ideas

- Standalone tablet mode (no server).
- X-Plane adapter; MSFS 2024 check.
- A plugin API for third-party sources (Python entry points), once the provider interfaces are stable.
- A shared library of checklists and profiles (contributions of content you own or that is freely licensed).
- Kneeboard templates.
- Downloads (exports, packages) from inside the Android app.
- More languages.

Requests: GitHub issues.
