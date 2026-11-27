# HTTP API

Everything the tablet and the configuration page do goes through a JSON API on the same port. The server documents it
itself: **`/api/docs`** (interactive) and **`/openapi.json`**.

- Reading is open on the home network. **Writes** (anything that changes data or settings) need the PIN when one is
  set, in the header `X-Kneedeck-Pin: <pin>`; a wrong or missing PIN answers `401`.
- Errors: `{"detail": "message"}`, or `{"detail": {"errors": {"field": "message"}}}` for forms. `404` also means
  "module switched off".
- Uploads are the raw file in the body (no multipart: simpler for old WebViews), with the name in the query, e.g.
  `POST /api/plans/upload?name=leg.pln`. Several files at once (tours) go as JSON `{"files": [{"name", "data": base64}]}`.
- Times are UTC, ISO 8601.

## Flight, airports, navigation

| Method | Path | |
|---|---|---|
| GET | `/api/client` | settings the tablet needs (language, units, modules) |
| GET | `/api/plan` | the active plan with its airports, charts and ATC sectors |
| GET | `/api/profile?tas=&climb_fpm=&climb_kt=&descent_fpm=&descent_kt=` | vertical profile of the active plan with the aircraft's climb and descent: samples `[distance, terrain, planned]` and their positions, waypoints, highest terrain per leg, top of climb / descent, safe level per leg, airspaces crossed, low parts |
| PUT | `/api/plan/active` | `{"id": plan id \| null}` (null = automatic) |
| GET | `/api/plans`, `/api/plans/{id}` | plans of every source; one plan |
| POST | `/api/plans/upload`, `/api/plans/manual` | add a plan (file / written) |
| DELETE | `/api/plans/{id}` | a plan uploaded or written in Kneedeck |
| GET | `/api/apt/{icao}` | an airport: frequencies, runways, approaches |
| GET | `/api/search`, `/api/locate`, `/api/radial` | search; position of an ident; radial/DME of a point |
| GET | `/api/map`, `/api/map/styles`, `/tiles/{style}/{z}/{x}/{y}.png` | map objects in a box; backgrounds |
| GET | `/api/layout/{icao}` | airport layout (GeoJSON from amdbgen) |
| GET, PUT | `/api/wx` | cached METAR/TAF; download for a list of airports |
| GET | `/api/charts/{icao}`, `/charts/file/{id}` | chart list; a chart (PDF) |

## Flights, tours, logbook

| Method | Path | |
|---|---|---|
| GET | `/api/flights/plans` | plans with flown state and tour leg; next flight and next leg |
| GET | `/api/flights/logbook?lnm=&kd=&merged=` | every flight of the chosen sources, linked to plan and leg; totals |
| GET | `/api/flights/track?key=` | tracks and planned route of a flight |
| PUT | `/api/flights/link` | `{"flight": key, "plan": id \| "" \| null}`: plan of a flight by hand |
| PUT | `/api/flights/mark` | `{"plan": id, "state": "flown" \| "todo" \| null}` |
| GET | `/api/tour` (`?tour=<id>`) | legs with status of the active (or chosen) tour, and the list of tours |
| POST | `/api/tour/import`, `/api/tour/details` | replace the legs (one file) / import leg details |
| PUT | `/api/tour/decision/{flight id}` | `{"choice": "flown" \| "repeat" \| null}` |
| POST | `/api/tour/fly/{n}` | make a leg the active plan |
| GET | `/api/tour/leg/{n}/show`, `/api/tour/map` | a leg for the map; every leg as a line |
| GET | `/api/tour/export/{tour.kmz \| logbook.kmz \| logbook.csv}` | Google Earth files and the logbook backup |
| GET, POST | `/api/tour/autoexport` | state of the automatic export; export now |
| GET, POST | `/api/tours` | list; create from files (`{"name", "files", "activate", "since"}`) |
| POST | `/api/tours/{id}/import`, `/api/tours/{id}/activate` | replace legs; activate (`none` = pause all) |
| PUT, DELETE | `/api/tours/{id}` | rename; delete (to `.trash`) |
| GET, POST | `/api/tours/logbook?start=&end=`, `/api/tours/from-logbook` | preview; create a tour from logbook flights |
| GET, DELETE | `/api/logbook`, `/api/logbook/{id}` | Kneedeck's own recordings |

## Content

| Method | Path | |
|---|---|---|
| GET, POST | `/api/checklists` | list; new (`{"aircraft", "copy_of"}`) |
| POST | `/api/checklists/import?aircraft=&filename=&first_page=` | PDF in the body → draft checklist |
| GET, PUT, DELETE | `/api/checklist/{id}` | read, save (validated), delete |
| GET, PUT, DELETE | `/api/checklist/{id}/source` | the attached PDF |
| GET, POST | `/api/aircraft` | profiles and their fields; new (`{"name", "copy_of"}`) |
| PUT, DELETE | `/api/aircraft/{id}` | save, delete |
| GET, POST | `/api/pack?profile=&checklist=` | export a package; import one (JSON body) |
| GET, PUT | `/api/kneeboard/{key}`, `/api/board/{key}` | kneeboard sheet and whiteboard of a flight |

## Live link and the simulator PC

| Method | Path | |
|---|---|---|
| POST | `/api/live` | a position from a source: `{"lat", "lon", "alt", "hdg", "trk", "gs", "ias", "vs", "on_ground", "aircraft"}` |
| GET | `/api/live`, `/api/live/stream` | latest state; Server-Sent Events for the tablets |
| GET, POST, DELETE | `/api/live/flights`, `/api/live/replay` | replay a Little Navmap logbook flight |
| GET, POST | `/api/sync`, `/api/sync/agent`, `/api/sync/request` | received files; agent heartbeat; "sync now" |
| PUT, DELETE | `/api/sync/file?name=&mtime=` | a file from the agent (Little Navmap database, logbook, plans) |
| GET, POST | `/api/chartjobs`, `/api/chartjobs/claim` | chart jobs; the agent takes one |
| POST, PUT | `/api/chartjobs/{icao}/progress`, `/fail`, `/result` | job progress and result (zip of PDFs + layout) |

## Configuration

`GET /api/config`, `PUT /api/config/general`, `PUT/GET /api/config/providers/{kind}`,
`POST /api/config/providers/{kind}/{id}/actions/{action}`, `PUT /api/config/modules/{id}` (`{"enabled"}`),
`PUT /api/config/modules/{id}/options`, `PUT /api/config/pin`, `POST /api/config/check-pin`, `GET /api/config/qr.svg`,
`GET /api/health`.
