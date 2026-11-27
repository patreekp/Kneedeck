# Kneedeck documentation

Kneedeck turns a tablet into an electronic flight bag for flight simulators. A server runs on your simulator PC
(or on a home server); tablets, phones and browsers on the same network open its pages.

> ⚠️ For flight simulation only. Not for real-world navigation.

> Early access: see the [roadmap](roadmap.md).

## User guide

| Page | What you find |
|---|---|
| [Getting started](guide/getting-started.md) | Install on one PC, or server + agent; connect a tablet; the Android app; first flight. |
| [The tablet, page by page](guide/tablet.md) | Flight (with the vertical profile), Airports, Charts, Search, Map, Tools, Checklists, Kneeboard, Flights. |
| [Flights: planning, tours, logbook](guide/flights.md) | Plans and the next flight, tours (import, progress, several tours), the logbook and how flights are linked. |
| [The map](guide/map.md) | Layers, symbols and colours (with the legend), VFR points, the vertical profile drawer, live aircraft, "View on the map". |
| [Checklists and aircraft](guide/checklists-and-aircraft.md) | Checklist editor, import from PDF, aircraft profiles, sharing packages. |
| [The simulator link](guide/simulator.md) | Live position, own logbook recorder, the agent, charts made by amdbgen, sync. |
| [Configuration](guide/configuration.md) | The `/config` page section by section, the data folder, PIN, environment variables. |
| [Troubleshooting](guide/troubleshooting.md) | The tablet does not find the server, no data from the simulator, and other common cases. |

## Reference

| Page | What you find |
|---|---|
| [Data formats](reference/data-formats.md) | Checklists, aircraft profiles, packages, tour files (CSV / Excel / KMZ / plans), the data folder. |
| [HTTP API](reference/api.md) | Endpoints for clients and sources; the interactive OpenAPI page. |
| [Architecture](reference/architecture.md) | Server, providers, modules, client, agent, Android shell. |
| [Development](reference/development.md) | Run from source, tests, demo data, build the Windows app, the Docker image and the APK. |
| [Roadmap](roadmap.md) | Done, in progress, planned, ideas. |
| [Design](DESIGN.md) | Architecture, main decisions, development phases. |
