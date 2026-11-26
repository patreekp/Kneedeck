"""Flight history and links (the Flights view: Planning / Tour / Logbook).

Every flight of every logbook source in one list, linked to the plan it flew and to its tour leg.

Sources: Little Navmap's logbook (`lnm`) and Kneedeck's own recordings (`kd`). The same flight in both (same departure,
take-off within MERGE_MIN minutes) can be shown as one row ("merge"), or as two.

Which plan a flight flew - generic rules first, source hints only add precision (any plan source works: plan folders,
uploads, written plans, future SimBrief...):
1. set by hand (Logbook: "Plan used")                                          <data>/state/flightlinks.json
2. recorded by Kneedeck: the plan active at block off
3. a hint of the source, when it has one: Little Navmap's `flightplan_file` (same file name as a plan in Kneedeck)
4. else: a plan with the same departure and arrival, the newest one saved before the take-off
A plan is "flown" when a flight is linked to it, or when marked by hand (Planning: "Mark as flown" / "Not flown yet",
<data>/state/planmarks.json).
"""

from __future__ import annotations

import datetime
import json
import os
import sqlite3
from pathlib import Path, PureWindowsPath

from ..tour.core import OWN_ID, utc

MERGE_MIN = 20


def _read(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def _mins(a: str, b: str) -> float:
    try:
        f = "%Y-%m-%dT%H:%M:%SZ"
        return abs((datetime.datetime.strptime(a, f) - datetime.datetime.strptime(b, f)).total_seconds()) / 60
    except (TypeError, ValueError):
        return 1e9


def lnm_flights(path: Path | None) -> list[dict]:
    if path is None:
        return []
    con = sqlite3.connect("file:" + path.as_posix() + "?mode=ro", uri=True)
    try:
        cols = {r[1] for r in con.execute("pragma table_info(logbook)")}

        def c(name: str, alt: str = "null") -> str:
            return name if name in cols else alt
        rows = con.execute(f"""select logbook_id, departure_ident, destination_ident, departure_time,
              {c('destination_time')}, {c('aircraft_name')}, {c('aircraft_registration')}, {c('distance_flown', '0')},
              {c('flightplan_file')}, {c('departure_name')}, {c('destination_name')},
              {c('aircraft_trail is not null', '0')} from logbook order by departure_time""").fetchall()
    finally:
        con.close()
    return [{"key": f"lnm:{r[0]}", "src": ["lnm"], "id": r[0], "dep": (r[1] or "").upper(), "arr": (r[2] or "").upper(),
             "off": utc(r[3]), "on": utc(r[4]), "aircraft": r[5] or "", "reg": r[6] or "", "nm": round(r[7] or 0),
             "plan_file": PureWindowsPath(r[8]).name if r[8] else "", "dep_name": r[9] or "", "arr_name": r[10] or "",
             "track": bool(r[11]), "ids": [r[0]]} for r in rows]


def kd_flights(recorder) -> list[dict]:
    if recorder is None:
        return []
    out = []
    for f in recorder.flights():
        off = utc(f.get("takeoff") or f["block_off"])
        out.append({"key": f"kd:{f['id']}", "src": ["kd"], "id": OWN_ID + f["id"], "dep": (f.get("dep") or "").upper(),
                    "arr": (f.get("arr") or "").upper(), "off": off, "on": utc(f.get("landing") or f.get("block_on")),
                    "block_off": f.get("block_off"), "block_on": f.get("block_on"), "aircraft": f.get("aircraft") or "",
                    "reg": "", "nm": f.get("nm") or 0, "rec_plan": f.get("plan"), "plan_file": "",
                    "dep_name": f.get("dep_name") or "", "arr_name": f.get("arr_name") or "",
                    "track": (f.get("points") or 0) >= 2, "incomplete": bool(f.get("incomplete")),
                    "landings": f.get("landings") or 0, "ids": [OWN_ID + f["id"]], "kd_id": f["id"]})
    return out


def merge(lnm: list[dict], kd: list[dict]) -> list[dict]:
    """The same flight recorded by both: one row (Kneedeck's details, Little Navmap's plan hint and names)."""
    out, used = [], set()
    for k in kd:
        m = next((x for x in lnm if x["key"] not in used and x["dep"] == k["dep"] and _mins(x["off"], k["off"]) <= MERGE_MIN),
                 None)
        if m is None:
            out.append(k)
            continue
        used.add(m["key"])
        row = dict(k)
        row.update(key=f"{k['key']}+{m['key']}", src=["lnm", "kd"], ids=m["ids"] + k["ids"],
                   plan_file=m["plan_file"], reg=m["reg"] or k["reg"],
                   arr=k["arr"] or m["arr"], dep_name=k["dep_name"] or m["dep_name"], arr_name=k["arr_name"] or m["arr_name"])
        out.append(row)
    return sorted(out + [x for x in lnm if x["key"] not in used], key=lambda f: f["off"] or "")


class History:
    def __init__(self, data_dir: Path):
        self.links_path = data_dir / "state" / "flightlinks.json"
        self.marks_path = data_dir / "state" / "planmarks.json"

    # ---- hand corrections ----------------------------------------------------------------------
    def links(self) -> dict:
        return _read(self.links_path)

    def set_link(self, flight_key: str, plan_id: str | None) -> None:
        """plan_id: a plan, "" = no plan, None = back to automatic."""
        d = self.links()
        if plan_id is None:
            d.pop(flight_key, None)
        else:
            d[flight_key] = plan_id
        _write(self.links_path, d)

    def marks(self) -> dict:
        return _read(self.marks_path)

    def set_mark(self, plan_id: str, state: str | None) -> None:
        d = self.marks()
        if state in ("flown", "todo"):
            d[plan_id] = state
        else:
            d.pop(plan_id, None)
        _write(self.marks_path, d)

    # ---- links ---------------------------------------------------------------------------------
    def link_plans(self, flights: list[dict], plans: list[dict]) -> None:
        """Sets f["plan"] (plan id or None) and f["plan_how"] on every flight. `plans`: Plans.list() summaries."""
        by_file = {}
        for p in plans:
            name = PureWindowsPath((p.get("file") or "").replace("/", "\\")).name.lower()
            if name:
                by_file.setdefault(name, p["id"])
        ids = {p["id"] for p in plans}
        hand = self.links()
        for f in flights:
            keys = [f["key"], *f["key"].split("+")]
            h = next((hand[k] for k in keys if k in hand), None)
            if h is not None:
                f["plan"], f["plan_how"] = (h or None), "hand"
                continue
            if f.get("rec_plan") in ids:
                f["plan"], f["plan_how"] = f["rec_plan"], "recorded"
                continue
            if f.get("plan_file") and f["plan_file"].lower() in by_file:
                f["plan"], f["plan_how"] = by_file[f["plan_file"].lower()], "source"
                continue
            cands = [p for p in plans if p.get("dep") == f["dep"] and p.get("arr") == f["arr"]
                     and _saved(p) <= (f["off"] or "")]
            best = max(cands, key=_saved, default=None)
            f["plan"], f["plan_how"] = (best["id"], "route") if best else (None, None)

    def plan_status(self, flights: list[dict], plans: list[dict]) -> dict[str, dict]:
        """plan id -> {"flown": bool, "flights": [keys], "last": date, "mark": "flown"|"todo"|None}"""
        marks = self.marks()
        out = {p["id"]: {"flights": [], "last": None, "mark": marks.get(p["id"])} for p in plans}
        for f in flights:
            if f.get("plan") in out:
                o = out[f["plan"]]
                o["flights"].append(f["key"])
                o["last"] = max(o["last"] or "", (f["off"] or "")[:10]) or None
        for o in out.values():
            o["flown"] = o["mark"] == "flown" or (bool(o["flights"]) and o["mark"] != "todo")
        return out


def _saved(p: dict) -> str:
    try:
        return datetime.datetime.fromtimestamp(p.get("mtime") or 0, datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (OSError, OverflowError, ValueError):
        return ""


def tour_links(tours, aliases: dict) -> dict[int, dict]:
    """logbook flight id -> {"tour", "tour_name", "n", "dep", "arr"} for every tour (each flight is in one tour)."""
    out: dict[int, dict] = {}
    for x in tours.list():
        t = tours.get(x["id"])
        for leg in t.legs(aliases):
            info = {"tour": t.id, "tour_name": t.name, "n": leg["n"], "dep": leg["dep"], "arr": leg["arr"]}
            for f in leg["flights"]:
                out[f["id"]] = info
            for f in leg["other"]:
                out[f["id"]] = dict(info, elsewhere=True, decision=f.get("decision"))
    return out
