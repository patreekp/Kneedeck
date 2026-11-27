# Data formats

All of Kneedeck's data are plain files (JSON, YAML, SQLite from Little Navmap) in one folder. Formats here are the
ones Kneedeck writes and accepts; they are validated by the server, so an invalid file is refused with a message.

## The data folder

```
<data>/
  config.yaml                settings (written by /config)
  .env                       secrets: API keys, PIN hash
  cache/                     ourairports/ (database), tiles/
  amdbgen/                   charts and airport layouts made by amdbgen
  content/
    checklists/<id>.json     checklists (+ the PDF they come from, .bak = previous version, .trash/)
    aircraft/<id>.json       aircraft profiles
  plans/                     plans uploaded or written on the tablet
  logbook/                   Kneedeck's own logbook: flights.json, tracks/<id>.json
  tours/                     state.json (active tour), <id>/ one folder per tour (see below)
  state/                     active_plan.json, kneeboard/, boards/, chartjobs.json, wx.json,
                             flightlinks.json (plan of a flight set by hand), planmarks.json (plan flown / not by hand)
  sync/                      files received from the agent or uploaded (Little Navmap database and logbook, plans)
```

## Checklist

`content/checklists/<id>.json` (`<id>`: letters, digits, `-`, `_`):

```json
{
  "aircraft": "Generic single-engine turboprop",
  "note": "shown under the title on the tablet (optional)",
  "source": "the PDF next to this file (optional, set by the page)",
  "chapters": [
    {"title": "Limits", "info": true, "sections": [
      {"title": "Typical figures", "items": [
        {"k": "info", "t": "Torque, max", "v": "see your aircraft", "ind": 0, "imp": false},
        {"k": "row", "cells": ["Final reserve", "45 min"]}
      ]}
    ]},
    {"title": "Normal procedures", "sections": [
      {"title": "Before start", "items": [
        {"k": "item", "t": "Battery", "v": "ON", "ind": 0, "imp": false},
        {"k": "item", "t": "Starter", "v": "ENGAGE", "ind": 1, "imp": true},
        {"k": "sub", "t": "COCKPIT"},
        {"k": "note", "t": "Wait for the oil pressure"},
        {"k": "warn", "t": "Propeller area clear"},
        {"k": "text", "t": "a plain line"}
      ]}
    ]}
  ]
}
```

Kinds (`k`): `item` (ticked; `ind` 0/1 indented, `imp` bold), `info` (not ticked), `sub`, `note`, `warn`, `text`,
`row`. A chapter with `"info": true` has nothing to tick. Limits: 500 characters per text, 5000 lines.

## Aircraft profile

`content/aircraft/<id>.json`:

```json
{"name": "TBM 850", "match": "TBM 850, TBM850", "reg": "", "callsign": "", "checklist": "tbm850",
 "tas": 300, "ff": 60.0, "fuel_unit": "gal", "fuel_type": "jet-a", "capacity": 282.0, "taxi": 2.0,
 "reserve_min": 45, "min_rwy": 3000, "climb_fpm": 1500, "climb_kt": 160, "descent_fpm": 1500,
 "descent_kt": 230, "notes": ""}
```

`fuel_unit`: `gal`, `L`, `lb`, `kg`. `fuel_type`: `avgas`, `jet-a`, `mogas`, `other`. `match`: comma-separated
keywords looked for (case-insensitive) in the simulator's aircraft title and the plan's aircraft. `min_rwy` in feet,
0 = no check. `climb_fpm`, `climb_kt`, `descent_fpm`, `descent_kt`: climb and descent for the vertical profile (ground
speed in kt), 0 = unknown.

## Package

`<name>.kneedeck.json`, made by ⤓ in `/config` → Content:

```json
{"kneedeck_pack": 1, "profile": { ...profile... }, "checklist": { ...checklist... }}
```

Either part may be missing. Left out on export: `source` (the PDF), `reg`, `callsign`. Import validates everything
before writing, takes new ids and never overwrites.

## Tours

### List (CSV or Excel)

Columns by name, English or Italian, separated by `;` or `,`; the first sheet of an `.xlsx`:

| Column | Also accepted |
|---|---|
| `number` | `numero`, `n`, `leg` |
| `group` | `continente`, `continent`, `gruppo` |
| `dep` / `departure` | `partenza`, `from`, `da` |
| `arr` / `arrival` | `arrivo`, `to`, `destination`, `a` |
| `alt1` / `alternate 1` | `alternato_1`, `alternate` |
| `alt2` / `alternate 2` | `alternato_2` |
| `notes` | `note`, `remarks` (`;`-separated); "not recorded" / "non registrata" = flown |

Optional detail columns, in the same file or in a separate details file matched by leg number: `waypoints`
(`ID: lat, lon | ID: lat, lon`), `poi` / `points of interest` (`+`-separated), `nm`, `minutes`, `altitude`, `checks`.

### Google Earth (KMZ / KML)

Each `LineString` placemark is a leg: departure and arrival from the first two ICAO codes in its name that are known
airports, else the airports within 5 nm of the line's ends; points in between become waypoints; a name starting with
`12.` gives the leg number; the enclosing folder is the group. A file with points only: the points named after
airports (or near one), in their order, make consecutive legs.

### Flight plans

Several `.pln` / `.lnmpln` files, or a `.zip`: one leg per plan, in natural file-name order (`2 …` before `10 …`); a
sub-folder of the zip is the group. The plans are kept in the tour (`plans/`) and used by *Fly this leg*.

### A tour folder

```
tours/<id>/
  meta.json       {"name", "created", "since": null | "all" | time, "periods": [[start, end|null], ...],
                   "claims": [flight ids], "origin": {"kind", "file"}}
  tour.json       the legs (tour.json.bak: the list before the last import)
  details.json    leg details imported separately
  decisions.json  flights that landed elsewhere: {"<flight id>": "flown" | "repeat"}
  plans/          plan files of the legs (tours made from plans)
```

A logbook flight belongs to one tour only: the tour that claims it (made from the logbook), else the one whose
`periods` contain its take-off time (UTC), else the oldest tour that asked to count earlier flights (`since`).

## Kneedeck's logbook

`logbook/flights.json`: a list of flights
`{"id", "dep", "dep_name", "arr", "arr_name", "block_off", "takeoff", "landing", "block_on", "landings", "nm",
"aircraft", "src", "plan", "incomplete", "points"}` (times in UTC, ISO 8601); `logbook/tracks/<id>.json`:
`[[unix time, lat, lon, altitude ft, on ground], ...]`.
