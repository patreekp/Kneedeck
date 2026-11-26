"""Flight plan model and parsers (Little Navmap .lnmpln, MSFS .pln).

Plan dict:
    format    "lnmpln" | "pln" | "manual"
    title     "DABC → DTTA"
    type      "VFR" | "IFR" | ""
    cruise    cruising altitude, ft (0 if unknown)
    aircraft  aircraft / performance profile name, "" if unknown
    dep, arr  ICAO codes (first and last airport waypoint)
    alternates [ICAO]
    wpts      [{id, name, type, lat, lon, alt, comment}]   departure and destination included
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from .geo import course, gc_nm, magnetic

MAX_PLAN_BYTES = 2_000_000


class PlanError(ValueError):
    pass


def _f(v, default=0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _finish(p: dict) -> dict:
    w = p["wpts"]
    if len(w) < 2:
        raise PlanError("a plan needs at least departure and destination")
    p.setdefault("dep", w[0]["id"].upper())
    p.setdefault("arr", w[-1]["id"].upper())
    p["title"] = p.get("title") or f"{p['dep']} → {p['arr']}"
    return p


def parse_lnmpln(data: bytes) -> dict:
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise PlanError(f"not a valid XML file: {e}") from e
    fp = root.find("Flightplan")
    if fp is None:
        raise PlanError("not a Little Navmap plan")
    wpts = []
    for w in fp.iterfind("Waypoints/Waypoint"):
        pos = w.find("Pos")
        if pos is None:
            continue
        wpts.append({"id": (w.findtext("Ident") or "").strip(), "name": w.findtext("Name") or "",
                     "type": (w.findtext("Type") or "").upper(), "comment": w.findtext("Comment") or "",
                     "lat": _f(pos.get("Lat")), "lon": _f(pos.get("Lon")), "alt": round(_f(pos.get("Alt")))})
    return _finish({
        "format": "lnmpln",
        "type": (fp.findtext("Header/FlightplanType") or "").upper(),
        "cruise": round(_f(fp.findtext("Header/CruisingAlt"))),
        "aircraft": fp.findtext("AircraftPerformance/Name") or fp.findtext("AircraftPerformance/Type") or "",
        "alternates": [a.findtext("Ident").upper() for a in fp.iterfind("Alternates/Alternate") if a.findtext("Ident")],
        "wpts": wpts,
    })


_DMS = re.compile(r"""([NSEW])\s*(\d+(?:\.\d+)?)\s*°\s*(?:(\d+(?:\.\d+)?)\s*')?\s*(?:(\d+(?:\.\d+)?)\s*")?""")


def parse_world_position(text: str) -> tuple[float, float, float]:
    """MSFS 'N36° 17' 7.00",E6° 37' 8.96",+002296.00' -> (lat, lon, alt_ft)."""
    parts = (text or "").split(",")
    if len(parts) < 2:
        raise PlanError(f"bad position {text!r}")
    out = []
    for p in parts[:2]:
        m = _DMS.search(p)
        if not m:
            raise PlanError(f"bad position {text!r}")
        v = _f(m.group(2)) + _f(m.group(3)) / 60 + _f(m.group(4)) / 3600
        out.append(-v if m.group(1) in "SW" else v)
    alt = _f(parts[2]) if len(parts) > 2 else 0.0
    return out[0], out[1], alt


_PLN_TYPE = {"AIRPORT": "AIRPORT", "INTERSECTION": "WAYPOINT", "VOR": "VOR", "NDB": "NDB", "USER": "USER"}


def parse_pln(data: bytes) -> dict:
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise PlanError(f"not a valid XML file: {e}") from e
    fp = root.find("FlightPlan.FlightPlan")
    if fp is None:
        raise PlanError("not an MSFS plan")
    wpts = []
    for w in fp.iterfind("ATCWaypoint"):
        lat, lon, alt = parse_world_position(w.findtext("WorldPosition") or "")
        ident = (w.findtext("ICAO/ICAOIdent") or w.get("id") or "").strip()
        wpts.append({"id": ident, "name": "", "type": _PLN_TYPE.get((w.findtext("ATCWaypointType") or "").upper(), "WAYPOINT"),
                     "comment": "", "lat": lat, "lon": lon, "alt": round(alt)})
    p = {"format": "pln", "type": (fp.findtext("FPType") or "").upper(), "cruise": round(_f(fp.findtext("CruisingAlt"))),
         "aircraft": "", "alternates": [], "wpts": wpts}
    if fp.findtext("DepartureID"):
        p["dep"] = fp.findtext("DepartureID").upper()
    if fp.findtext("DestinationID"):
        p["arr"] = fp.findtext("DestinationID").upper()
    return _finish(p)


def parse_plan(filename: str, data: bytes) -> dict:
    if len(data) > MAX_PLAN_BYTES:
        raise PlanError("file too large")
    name = filename.lower()
    if name.endswith(".lnmpln"):
        return parse_lnmpln(data)
    if name.endswith(".pln"):
        return parse_pln(data)
    raise PlanError("unsupported file type: use .lnmpln or .pln")


def plan_legs(plan: dict, magvar_at) -> tuple[list[dict], float]:
    """Waypoints with leg distance, cumulative distance, magnetic and true course.
    `magvar_at(lat, lon)` gives the variation for each leg's start point."""
    out, tot = [], 0.0
    w = plan["wpts"]
    for i, p in enumerate(w):
        q = dict(p)
        if i == 0:
            q.update(dist=0, total=0, crs=None, tcrs=None)
        else:
            a, b = (w[i - 1]["lat"], w[i - 1]["lon"]), (p["lat"], p["lon"])
            d = gc_nm(a, b)
            tot += d
            tc = course(a, b)
            q.update(dist=round(d, 1), total=round(tot, 1), crs=magnetic(tc, magvar_at(*a)), tcrs=round(tc, 1))
        out.append(q)
    return out, round(tot, 1)
