# Getting started

Downloads are on the [Releases](https://github.com/patreekp/kneedeck/releases) page: the Windows zip (server and
agent), the Android APK, and the Docker image `ghcr.io/patreekp/kneedeck`.

The Windows files are not code-signed: on the first start SmartScreen may show "Windows protected your PC"; choose
*More info* → *Run anyway*.

## 1. Choose where the server runs

**One PC.** The simulator and Kneedeck on the same Windows PC. Unzip the Windows build and double-click
`Kneedeck.exe`. An icon appears in the system tray (open the app, configuration, QR code for the tablet, start with
Windows, quit). The first start opens the configuration page in your browser. Kneedeck reads Little Navmap's
database and logbook directly on this PC, if Little Navmap is installed.

**Simulator PC + home server.** The server runs all the time on a home server (Docker, Linux or Windows), the
simulator PC runs only the small **agent**:

1. On the server: save [`packaging/docker-compose.example.yml`](../../packaging/docker-compose.example.yml) as
   `docker-compose.yml` in an empty folder and run `docker compose up -d` (update later with
   `docker compose pull && docker compose up -d`). The server listens on port **7520**; settings and data go to
   `./data`.
2. On the simulator PC: double-click `Kneedeck Agent.exe` (it is in the same Windows build). It finds the server on the
   network, then every 30 s sends what changed: the Little Navmap database and logbook, your saved flight plans; with
   the simulator running it relays the live position. See [The simulator link](simulator.md).

**From source** (any OS, for trying or developing): see [Development](../reference/development.md).

## 2. Connect a tablet

- **Any browser**: open the address shown in the tray menu or in `/config` → *Connect a tablet*, e.g.
  `http://192.168.1.20:7520/`. Scan the QR code shown there with the tablet's camera.
- **Android app** (recommended on old tablets: full screen, screen kept on, its own PDF viewer for charts): install
  the APK from the Releases page (allow "install unknown apps" for the browser or file manager); it finds the server on the network by itself, or you type the address. The round button at the top right
  opens *Settings* (the configuration page) and *Change server*.

The tablet keeps nothing important: everything is on the server, so several tablets show the same flight.

## 3. Data sources

Open `/config` → *Data sources*:

- **Airports and navaids**: Little Navmap (the simulator's data, airspaces and approaches) if you have it; otherwise
  press *Download* in **OurAirports** (real-world data, about 15 MB). Several sources can be on: the first that has
  the data answers; change the order with the arrows.
- **Flight plans**: the folders where Little Navmap or MSFS save plans (found by themselves on the simulator PC),
  plus plans uploaded or written on the tablet.
- **Charts**: folders with your PDF charts (one folder per airport, or file names starting with the ICAO code), and
  **amdbgen**, which makes airport diagrams and approach charts from the simulator's data on the simulator PC.
- **Weather**: real METAR / TAF from aviationweather.gov, downloaded only when you press *Refresh*.
- **Map backgrounds**: OpenStreetMap, and CARTO (dark / light, free key).
- **Terrain** (vertical profile): the GLOBE files, found by themselves if Little Navmap uses them, otherwise *Download*
  (about 300 MB); without them, the Open-Meteo service, once per route.

## 4. First flight

1. Save a flight plan in Little Navmap (or MSFS). In automatic mode the tablet follows the newest plan saved.
2. The **Flight** page shows departure, arrival, alternates, the vertical profile, the route and the airport charts.
3. Before taxi, open **Kneeboard** (frequencies are already there) and **Checklists**.
4. In the air, the **Map** shows your aircraft (with the Live module on) and the route.

## 5. Optional modules

`/config` → *Modules* switches on what you want: **Live** (aircraft position), **Logbook** (Kneedeck records your
flights), **Tour** (long series of legs), Checklists, Kneeboard. What is off disappears from the tablet.

## Try it with demo data

No simulator at hand? `python scripts/demo_data.py demo-data` builds a folder with public data only (OurAirports
and a made-up tour around the Mediterranean, five legs already flown), then `kneedeck server --data demo-data`.
