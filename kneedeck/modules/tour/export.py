"""Tour exports (P6b), ported from the old EFB's export.py:

    logbook.csv     same format as Little Navmap's CSV export (backup)
    logbook.kmz     Google Earth: one folder per flight, real track (gx:Track from the LNM logbook) + planned route
    tour.kmz        Google Earth: every leg of the tour coloured by status, + airports
"""

from __future__ import annotations

import csv
import datetime
import decimal
import gzip
import io
import re
import sqlite3
import zipfile
import zlib
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

from ...core.geo import gc_nm

# Labels inside the Google Earth files, in the language set on /config (the old EFB wrote Italian)
LABELS = {
    "en": {"plan": "Plan", "legs": "Legs", "next": "Next", "flown": "Flown", "todo": "To fly", "airports": "Airports",
           "poi": "Points of interest", "leg": "Leg"},
    "it": {"plan": "Piano", "legs": "Tratte", "next": "Prossima", "flown": "Volate", "todo": "Da fare", "airports": "Aeroporti",
           "poi": "Punti di interesse", "leg": "Tratta"},
}


def labels_for(lang: str) -> dict:
    return LABELS.get(lang, LABELS["en"])


# KML colours are aabbggrr
C_FLOWN, C_TRACK, C_NEXT, C_TODO, C_ROUTE = "ff0055ff", "990055ff", "ffff00aa", "b3ffffff", "99ffffff"


def unpack(blob) -> str:
    """LNM logbook BLOBs are compressed (gzip, or zlib with a 4-byte length in front)."""
    if blob is None:
        return ""
    if isinstance(blob, str):
        return blob
    for f in (gzip.decompress, lambda b: zlib.decompress(b[4:]), zlib.decompress):
        try:
            return f(blob).decode("utf-8", "replace")
        except Exception:
            continue
    return ""


def read_logbook(path: Path) -> list[dict]:
    con = sqlite3.connect("file:" + path.as_posix() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in con.execute("select * from logbook order by departure_time")]
    finally:
        con.close()


# ---------------------------------------------------------------- logbook.csv
CSV_COLS = ["aircraft_name", "aircraft_type", "aircraft_registration", "flightplan_number", "flightplan_cruise_altitude",
            "flightplan_file", "performance_file", "block_fuel", "trip_fuel", "used_fuel", "is_jetfuel", "grossweight",
            "distance", "distance_flown", "departure_ident", "departure_name", "departure_runway", "departure_lonx",
            "departure_laty", "departure_alt", "departure_time", "departure_time_sim", "destination_ident",
            "destination_name", "destination_runway", "destination_lonx", "destination_laty", "destination_alt",
            "destination_time", "destination_time_sim", "route_string", "simulator", "description", "flightplan",
            "aircraft_perf", "aircraft_trail"]
CSV_HDR = ["Aircraft Name", "Aircraft Type", "Aircraft Registration", "Flightplan Number", "Flightplan Cruise Altitude",
           "Flightplan File", "Performance File", "Block Fuel", "Trip Fuel", "Used Fuel", "Is Jetfuel", "Gross Weight",
           "Distance", "Distance Flown", "Departure Ident", "Departure Name", "Departure Runway", "Departure Lonx",
           "Departure Laty", "Departure Alt", "Departure Time", "Departure Time Sim", "Destination Ident",
           "Destination Name", "Destination Runway", "Destination Lonx", "Destination Laty", "Destination Alt",
           "Destination Time", "Destination Time Sim", "Route String", "Simulator", "Description", "Flightplan",
           "Aircraft Perf", "Aircraft Trail"]


def logbook_csv(rows: list[dict]) -> bytes:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(CSV_HDR)
    for r in rows:
        line = []
        for c in CSV_COLS:
            v = r.get(c)
            if c in ("flightplan", "aircraft_perf", "aircraft_trail"):
                v = unpack(v)
            elif v is None:
                v = ""
            elif isinstance(v, float):   # LNM (Qt) rounds half up: 6686.578125 -> 6686.57813
                v = str(decimal.Decimal(v).quantize(decimal.Decimal("0.00001"), rounding=decimal.ROUND_HALF_UP))
            line.append(v)
        w.writerow(line)
    return out.getvalue().encode("utf-8")


# ---------------------------------------------------------------- KML helpers
def x(s) -> str:
    return escape(str(s if s is not None else ""))


def kmz_bytes(kml: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("doc.kml", kml)
    return buf.getvalue()


def gpx_points(gpx: str) -> list[tuple]:
    """[(when, lon, lat, alt_m)] from LNM's GPX track."""
    if not gpx:
        return []
    try:
        root = ET.fromstring(gpx)
    except ET.ParseError:
        return []
    pts = []
    for p in root.iter():
        if p.tag.endswith("trkpt"):
            ele = when = None
            for ch in p:
                if ch.tag.endswith("ele"):
                    ele = ch.text
                elif ch.tag.endswith("time"):
                    when = ch.text
            pts.append((when, float(p.get("lon")), float(p.get("lat")), float(ele or 0)))
    return pts


def plan_points(lnmpln: str) -> list[tuple]:
    if not lnmpln:
        return []
    try:
        root = ET.fromstring(lnmpln)
    except ET.ParseError:
        return []
    out = []
    for wp in root.iter("Waypoint"):
        pos = wp.find("Pos")
        if pos is not None:
            out.append((wp.findtext("Ident") or "", float(pos.get("Lon")), float(pos.get("Lat"))))
    return out


def style(sid: str, color: str, width: float) -> str:
    return f'<Style id="{sid}"><LineStyle><color>{color}</color><width>{width}</width></LineStyle></Style>'


def _doc(parts: list[str]) -> str:
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2" '
            'xmlns:gx="http://www.google.com/kml/ext/2.2"><Document>' + "".join(parts) + "</Document></kml>")


# ---------------------------------------------------------------- logbook.kmz
def flight_labels(legs: list[dict], rows: list[dict]) -> dict:
    """logbook_id -> leg number (38a/38b when a leg has several flights). Flights outside the tour: none."""
    by_leg: dict[str, list] = {}
    for leg in legs:
        for f in leg["flights"] + leg["other"]:
            by_leg.setdefault(leg["n"], []).append(f["id"])
    assigned = {i for ids in by_leg.values() for i in ids}
    for r in rows:   # unassigned flights (e.g. back to the same airport): to the leg that leaves from there
        if r["logbook_id"] in assigned:
            continue
        leg = next((lg for lg in legs if lg["dep"] == (r["departure_ident"] or "").upper() and (lg["flights"] or lg["other"])), None)
        if leg:
            by_leg[leg["n"]].append(r["logbook_id"])
    order = {r["logbook_id"]: r["departure_time"] or "" for r in rows}
    labels = {}
    for n, ids in by_leg.items():
        ids = sorted(ids, key=lambda i: order.get(i, ""))
        for k, i in enumerate(ids):
            labels[i] = n if len(ids) == 1 else f"{n}{'abcdefghij'[k] if k < 10 else k}"
    return labels


def logbook_kml(legs: list[dict], rows: list[dict], title: str = "Logbook", lang: str = "en") -> str:
    lab_t = labels_for(lang)
    labels = flight_labels(legs, rows)

    def sortkey(r):
        m = re.match(r"(\d+)(\w*)", labels.get(r["logbook_id"], ""))
        return (0, int(m.group(1)), m.group(2), "") if m else (1, 0, "", r["departure_time"] or "")

    parts = [f"<name>{x(title)}</name><open>1</open>"
             f"<snippet>Kneedeck · {datetime.datetime.now():%Y-%m-%d %H:%M}</snippet>",
             style("track_n", C_TRACK, 6), style("track_h", C_TRACK, 8),
             '<StyleMap id="track"><Pair><key>normal</key><styleUrl>#track_n</styleUrl></Pair>'
             '<Pair><key>highlight</key><styleUrl>#track_h</styleUrl></Pair></StyleMap>',
             style("route", C_ROUTE, 2)]
    for r in sorted(rows, key=sortkey):
        lab = labels.get(r["logbook_id"])
        name = (f"{lab + '. ' if lab else ''}{r['departure_name'] or ''} ({r['departure_ident']}) to "
                f"{r['destination_name'] or ''} ({r['destination_ident']})")
        pts = gpx_points(unpack(r.get("aircraft_trail")))
        plan = plan_points(unpack(r.get("flightplan")))
        desc = (f"{(r['departure_time'] or '')[:16].replace('T', ' ')} · {r['aircraft_name'] or ''} {r['aircraft_registration'] or ''}"
                f" · {round(r['distance_flown'] or 0)} nm")
        parts.append(f"<Folder><name>{x(name)}</name><description>{x(desc)}</description>")
        if pts:
            whens = "".join(f"<when>{x(p[0])}</when>" for p in pts if p[0])
            coords = "".join(f"<gx:coord>{p[1]:.6f} {p[2]:.6f} {p[3]:.1f}</gx:coord>" for p in pts)
            if whens and whens.count("<when>") == len(pts):
                parts.append(f"<Placemark><name>{x(name)}</name><styleUrl>#track</styleUrl><gx:Track>"
                             f"<altitudeMode>absolute</altitudeMode>{whens}{coords}</gx:Track></Placemark>")
            else:
                line = " ".join(f"{p[1]:.6f},{p[2]:.6f},{p[3]:.1f}" for p in pts)
                parts.append(f"<Placemark><name>{x(name)}</name><styleUrl>#track</styleUrl><LineString>"
                             f"<altitudeMode>absolute</altitudeMode><coordinates>{line}</coordinates></LineString></Placemark>")
        if len(plan) >= 2:
            line = " ".join(f"{p[1]:.6f},{p[2]:.6f},0" for p in plan)
            parts.append(f"<Placemark><name>{lab_t['plan']}: {x(' '.join(p[0] for p in plan))}</name><visibility>0</visibility>"
                         f"<styleUrl>#route</styleUrl><LineString><tessellate>1</tessellate>"
                         f"<coordinates>{line}</coordinates></LineString></Placemark>")
        parts.append("</Folder>")
    return _doc(parts)


# ---------------------------------------------------------------- tour.kmz
def tour_kml(legs: list[dict], apt_pos: dict, title: str = "Tour", lang: str = "en") -> str:
    """apt_pos: ICAO -> (lat, lon, name). Leg details (waypoints, points of interest, nm, minutes) when imported."""
    lab = labels_for(lang)
    parts = [f"<name>{x(title)}</name><open>1</open>"
             f"<snippet>Kneedeck · {datetime.datetime.now():%Y-%m-%d %H:%M}</snippet>",
             style("flown", C_FLOWN, 3), style("next", C_NEXT, 7), style("todo", C_TODO, 3),
             '<Style id="apt"><IconStyle><scale>0.8</scale><Icon><href>http://maps.google.com/mapfiles/kml/shapes/airports.png'
             '</href></Icon></IconStyle></Style>',
             '<Style id="poi"><IconStyle><color>ff00ffff</color><scale>0.9</scale><Icon><href>'
             'http://maps.google.com/mapfiles/kml/shapes/camera.png</href></Icon></IconStyle></Style>']
    groups: dict = {}
    for leg in legs:
        st = "next" if leg["next"] else ("flown" if leg["status"] == "flown" else "todo")
        a, b = apt_pos.get(leg["dep"]), apt_pos.get(leg["arr"])
        if not a or not b:
            continue
        wpts = leg.get("wpts") or []
        pts = [(a[1], a[0])] + [(w["lon"], w["lat"]) for w in wpts] + [(b[1], b[0])]
        nm = leg.get("nm") or gc_nm(a[:2], b[:2])
        info = f"{nm} nm" + (f", ~{leg['min']} min" if leg.get("min") else "")
        name = f"{leg['n']}. {leg['dep']} → {leg['arr']} ({info})"
        desc = " · ".join((leg.get("poi") or []) + leg["notes"])
        line = " ".join(f"{p[0]:.6f},{p[1]:.6f},0" for p in pts)
        groups.setdefault((leg["group"], st), []).append(
            f"<Placemark><name>{x(name)}</name><description>{x(desc)}</description><styleUrl>#{st}</styleUrl>"
            f"<LineString><tessellate>1</tessellate><coordinates>{line}</coordinates></LineString></Placemark>")
    conts: list[str] = []
    for leg in legs:
        if leg["group"] not in conts:
            conts.append(leg["group"])
    parts.append(f"<Folder><name>{lab['legs']}</name><open>1</open>")
    for c in conts:
        parts.append(f"<Folder><name>{x(c or '—')}</name>")
        for st in ("next", "flown", "todo"):
            if (c, st) in groups:
                parts.append(f"<Folder><name>{lab[st]}</name>{''.join(groups[(c, st)])}</Folder>")
        parts.append("</Folder>")
    parts.append("</Folder>")
    seen, apts = set(), []
    for leg in legs:
        for k in (leg["dep"], leg["arr"]):
            if k in seen or k not in apt_pos:
                continue
            seen.add(k)
            lat, lon, nm = apt_pos[k]
            apts.append(f"<Placemark><name>{x(k)}</name><description>{x(nm)}</description><styleUrl>#apt</styleUrl>"
                        f"<Point><coordinates>{lon:.6f},{lat:.6f},0</coordinates></Point></Placemark>")
    parts.append(f"<Folder><name>{lab['airports']}</name><visibility>1</visibility>{''.join(apts)}</Folder>")
    pois = []
    for leg in legs:
        for i, w in enumerate(leg.get("wpts") or []):
            poi = leg.get("poi") or []
            nm = poi[i] if i < len(poi) else w["id"]
            pois.append(f"<Placemark><name>{x(nm)}</name><description>{lab['leg']} {x(leg['n'])}</description><styleUrl>#poi</styleUrl>"
                        f"<Point><coordinates>{w['lon']:.6f},{w['lat']:.6f},0</coordinates></Point></Placemark>")
    if pois:
        parts.append(f"<Folder><name>{lab['poi']}</name>{''.join(pois)}</Folder>")
    return _doc(parts)
