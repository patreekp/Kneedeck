"""Build a demo data folder (for screenshots, documentation and trying Kneedeck without a simulator).

    python scripts/demo_data.py <folder>          then:  kneedeck server --data <folder>

What it makes, with public data only (no personal data):
- airports, runways, frequencies and navaids from OurAirports (public domain; downloaded, ~15 MB);
- a made-up tour "Mediterranean Hop", ten legs around Italy, France and the islands;
- the first five legs flown and recorded by Kneedeck (tracks along a great circle, a climb and a descent);
- a plan for the next leg, over the mountains of Sardinia (for the vertical profile); the example checklists and
  aircraft profiles (shipped with Kneedeck).
"""

from __future__ import annotations

import datetime
import json
import math
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

from kneedeck.app import create_app
from kneedeck.config import load_settings

TOUR = """number;group;departure;arrival;alternate 1;alternate 2;notes
1;Tyrrhenian;LIRA;LIRQ;LIRP;;Rome Ciampino to Florence along the coast
2;Tyrrhenian;LIRQ;LIMJ;LIMC;;over the Apennines
3;Riviera;LIMJ;LFMN;LFMD;;the Riviera at 4500 ft
4;Islands;LFMN;LFKJ;LFKB;;open sea crossing: life vests
5;Islands;LFKJ;LIEO;LIEA;;Strait of Bonifacio
6;Islands;LIEO;LIEE;LIEA;;along Sardinia
7;South;LIEE;LICJ;LICT;;longest sea leg
8;South;LICJ;LICC;LICR;;Etna in sight
9;South;LICC;LIRN;LIRI;;Strait of Messina
10;South;LIRN;LIRA;LIRL;;back to Rome
"""
FLOWN = [("LIRA", "LIRQ", 5500), ("LIRQ", "LIMJ", 7500), ("LIMJ", "LFMN", 4500), ("LFMN", "LFKJ", 8500), ("LFKJ", "LIEO", 6500)]
AIRCRAFT = "Generic single-engine turboprop (demo)"


def gc(a, b, f):
    """Point at fraction f of the great circle a -> b ((lat, lon) degrees)."""
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    d = 2 * math.asin(math.sqrt(math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2))
    if d == 0:
        return a
    A, B = math.sin((1 - f) * d) / math.sin(d), math.sin(f * d) / math.sin(d)
    x = A * math.cos(la1) * math.cos(lo1) + B * math.cos(la2) * math.cos(lo2)
    y = A * math.cos(la1) * math.sin(lo1) + B * math.cos(la2) * math.sin(lo2)
    z = A * math.sin(la1) + B * math.sin(la2)
    return math.degrees(math.atan2(z, math.hypot(x, y))), math.degrees(math.atan2(y, x))


def main(folder: str) -> None:
    data = Path(folder)
    data.mkdir(parents=True, exist_ok=True)
    c = TestClient(create_app(load_settings(data_dir=data)))
    for m in ("tour", "logbook", "live", "checklists", "kneeboard"):
        c.put(f"/api/config/modules/{m}", json={"enabled": True})
    nav = c.get("/api/config/providers/navdata").json()
    c.put("/api/config/providers/navdata", json=[{"id": p["id"], "enabled": p["id"] == "ourairports", "options": p["options"]}
                                                 for p in nav])
    print("downloading OurAirports...")
    c.post("/api/config/providers/navdata/ourairports/actions/download")
    for _ in range(600):
        task = next(p for p in c.get("/api/config/providers/navdata").json() if p["id"] == "ourairports").get("task") or {}
        if task and not task.get("running"):
            break
        time.sleep(1)
    if task.get("error"):
        sys.exit(f"OurAirports download failed: {task['error']}")

    def apt(code):
        a = c.get(f"/api/apt/{code}").json()
        return a["lat"], a["lon"], a.get("name", "")

    # five flights recorded by Kneedeck (the recorder's own files)
    lb = data / "logbook"
    (lb / "tracks").mkdir(parents=True, exist_ok=True)
    flights, t0 = [], datetime.datetime(2026, 11, 2, 9, 0, tzinfo=datetime.UTC)
    for i, (dep, arr, cruise) in enumerate(FLOWN, 1):
        a, b = apt(dep), apt(arr)
        off = t0 + datetime.timedelta(days=2 * i, minutes=37 * i)
        dist = 60 * math.degrees(2 * math.asin(math.sqrt(                          # great circle, nm
            math.sin(math.radians(b[0] - a[0]) / 2) ** 2 + math.cos(math.radians(a[0])) * math.cos(math.radians(b[0]))
            * math.sin(math.radians(b[1] - a[1]) / 2) ** 2)))
        n, track = max(20, round(dist / 215 * 60) + 8), []                     # minutes at ~215 kt + climb / descent
        for k in range(n + 1):
            f = k / n
            lat, lon = gc(a[:2], b[:2], f)
            alt = cruise * min(1.0, f / 0.2, (1 - f) / 0.25)
            track.append([(off + datetime.timedelta(seconds=60 * k)).timestamp(), round(lat, 6), round(lon, 6),
                          round(alt), k in (0, n)])
        iso = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
        flights.append({"dep": dep, "dep_name": a[2], "block_off": iso(off - datetime.timedelta(minutes=8)),
                        "aircraft": AIRCRAFT, "src": "DEMO", "takeoff": iso(off), "landing": iso(off + datetime.timedelta(minutes=n)),
                        "landings": 1, "id": i, "arr": arr, "arr_name": b[2],
                        "block_on": iso(off + datetime.timedelta(minutes=n + 6)), "nm": round(dist), "incomplete": False,
                        "points": len(track)})
        (lb / "tracks" / f"{i}.json").write_text(json.dumps(track), encoding="utf-8")
    (lb / "flights.json").write_text(json.dumps(flights, indent=1), encoding="utf-8")

    # the tour (counting the flights made before it was imported), progress from Kneedeck's logbook
    c.put("/api/config/modules/tour/options", json={"progress": "kneedeck"})
    c.post("/api/tours", json={"name": "Mediterranean Hop", "since": "all", "activate": True,
                               "files": [{"name": "mediterranean.csv",
                                          "data": __import__("base64").b64encode(TOUR.encode()).decode()}]})
    # next leg as the active plan, and a profile that matches the demo aircraft
    c.post("/api/tour/fly/6")
    # ... written again with a route over the mountains and a cruise, for the vertical profile (TOC / TOD, safe level)
    c.delete("/api/plans/" + c.get("/api/plan").json()["id"])
    c.post("/api/plans/manual", json={"dep": "LIEO", "arr": "LIEE", "route": "PED", "cruise": 6500, "type": "VFR",
                                      "alternates": ["LIEA"]})
    c.post("/api/aircraft", json={"name": "Demo turboprop", "copy_of": "generic-turboprop-single"})
    prof = next(p for p in c.get("/api/aircraft").json()["profiles"] if p["id"] == "demo-turboprop")
    c.put("/api/aircraft/demo-turboprop", json={**{k: prof[k] for k in prof if k not in ("id", "example")},
                                                "match": "turboprop", "reg": "D-EMOK", "callsign": "DEMO1"})
    print(f"demo data ready in {data}: kneedeck server --data {data}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "demo-data")
