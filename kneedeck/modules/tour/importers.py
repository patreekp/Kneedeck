"""Tour imports (P6c): the format is recognised from the content of the file(s).

    CSV / .xlsx       the table of legs (P6a, P6d)
    .kmz / .kml       Google Earth / My Maps: each line is a leg (P6c-1)
    .pln / .lnmpln    one plan per leg, several files or a .zip of them, in file-name order (P6c-2)
    logbook           Little Navmap / Kneedeck flights between two dates (P6c-3, see from_flights)

Every importer returns legs in the format of core.parse_rows: {"n", "group", "dep", "arr", "alts", "notes", ...details}.
"""

from __future__ import annotations

import io
import itertools
import re
import zipfile
from collections.abc import Callable
from pathlib import PurePosixPath
from xml.etree import ElementTree as ET

from ...core.geo import gc_nm
from ...core.plan import PlanError, parse_plan
from .core import TourError, _nkey, parse_rows, read_table
from .export import LABELS

PLAN_EXT = (".pln", ".lnmpln")
_ICAO = re.compile(r"\b[A-Z][A-Z0-9]{3}\b")
_LEGNO = re.compile(r"^\s*(\d+[A-Za-z]?)\s*[.):-]\s*")
STATUS_FOLDERS = {v.lower() for lab in LABELS.values() for k, v in lab.items() if k in ("next", "flown", "todo")}
MAX_WPTS = 60
NEAR_NM = 5.0

Airport = Callable[[str], dict | None]                 # ICAO -> {"lat", "lon", ...} or None
Nearest = Callable[[float, float], str | None]          # lat, lon -> ICAO within a few nm, or None


# ---------------------------------------------------------------------------------------- detection
def detect(files: list[tuple[str, bytes]]) -> str:
    """"table" | "kml" | "plans" for what was sent (one or more files)."""
    if not files:
        raise TourError("no file")
    kinds = {_kind(name, data) for name, data in files}
    if len(files) > 1:
        if kinds == {"plans"}:
            return "plans"
        raise TourError("several files can only be flight plans (.pln / .lnmpln)")
    return kinds.pop()


def _kind(name: str, data: bytes) -> str:
    low = name.lower()
    if data[:2] == b"PK":
        try:
            names = [n.lower() for n in zipfile.ZipFile(io.BytesIO(data)).namelist()]
        except zipfile.BadZipFile as e:
            raise TourError("damaged zip file") from e
        if any(n.endswith(".kml") for n in names):
            return "kml"
        if any(n.endswith(PLAN_EXT) for n in names):
            return "plans"
        if any(n.startswith("xl/") for n in names):
            return "table"
        raise TourError("the zip holds neither a KML nor flight plans")
    head = data[:2000].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if low.endswith(PLAN_EXT) or b"<simbase.document" in head or b"<littlenavmap" in head:
        return "plans"
    if low.endswith(".kml") or b"<kml" in head:
        return "kml"
    return "table"


# ----------------------------------------------------------------------------------------------- KML
def _strip(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _coords(text: str | None) -> list[tuple[float, float]]:
    out = []
    for tok in (text or "").split():
        p = tok.split(",")
        try:
            out.append((float(p[1]), float(p[0])))          # KML is lon,lat
        except (IndexError, ValueError):
            continue
    return out


def _thin(pts: list, most: int) -> list:
    if len(pts) <= most:
        return pts
    step = len(pts) / most
    return [pts[int(i * step)] for i in range(most)]


def parse_kml(data: bytes, airport: Airport, nearest: Nearest) -> list[dict]:
    """Each line (LineString) = a leg: airports from the ICAO codes in its name, else the airports nearest to its
    ends; the points between = waypoints. A file with points only: the points named after airports, in order."""
    if data[:2] == b"PK":
        z = zipfile.ZipFile(io.BytesIO(data))
        kml = next((n for n in z.namelist() if n.lower() == "doc.kml"), None) or \
            next(n for n in z.namelist() if n.lower().endswith(".kml"))
        data = z.read(kml)
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise TourError(f"not a readable KML: {e}") from e

    lines, points = [], []

    def walk(el, folders):
        tag = _strip(el.tag)
        if tag in ("Folder", "Document"):
            nm = next((c.text or "" for c in el if _strip(c.tag) == "name"), "")
            folders = [*folders, nm.strip()]
        if tag == "Placemark":
            name = next((c.text or "" for c in el if _strip(c.tag) == "name"), "").strip()
            group = next((f for f in reversed(folders[1:]) if f and f.lower() not in STATUS_FOLDERS), "")
            for g in el.iter():
                t = _strip(g.tag)
                if t == "LineString":
                    c = next((x.text for x in g if _strip(x.tag) == "coordinates"), "")
                    lines.append((name, group, _coords(c)))
                    return
                if t == "Point":
                    c = next((x.text for x in g if _strip(x.tag) == "coordinates"), "")
                    pts = _coords(c)
                    if pts:
                        points.append((name, group, pts[0]))
                    return
            return
        for c in el:
            walk(c, folders)

    walk(root, [])

    def known(code: str) -> bool:
        a = airport(code)
        return bool(a and a.get("lat") is not None)

    legs = []
    for i, (name, group, pts) in enumerate(lines, 1):
        if len(pts) < 2:
            continue
        codes = [c for c in _ICAO.findall(name.upper()) if known(c)]
        dep = codes[0] if len(codes) >= 2 else nearest(*pts[0])
        arr = codes[1] if len(codes) >= 2 else nearest(*pts[-1])
        if not dep or not arr:
            continue
        m = _LEGNO.match(name)
        mid = _thin(pts[1:-1], MAX_WPTS)
        nm = round(sum(gc_nm(a, b) for a, b in itertools.pairwise(pts)))
        legs.append({"n": m.group(1) if m else str(i), "group": group, "dep": dep, "arr": arr, "alts": [], "notes": [],
                     "wpts": [{"id": f"WP{k}", "lat": round(p[0], 6), "lon": round(p[1], 6)} for k, p in enumerate(mid, 1)],
                     "nm": nm})
    if legs:
        if all(_LEGNO.match(n) for n, _, p in lines if len(p) >= 2):
            legs.sort(key=lambda leg: _nkey(leg["n"]))      # e.g. Kneedeck's own tour KMZ, grouped by status
        return _renumber_if_clash(legs)
    # points only: airports in the order of the file
    seq = []
    for name, group, p in points:
        codes = [c for c in _ICAO.findall(name.upper()) if known(c)]
        code = codes[0] if codes else nearest(*p)
        if code and (not seq or seq[-1][0] != code):
            seq.append((code, group))
    legs = [{"n": str(k), "group": g, "dep": a, "arr": b, "alts": [], "notes": []}
            for k, ((a, _), (b, g)) in enumerate(itertools.pairwise(seq), 1)]
    if not legs:
        raise TourError("no legs found in the KML: lines between airports, or points named after airports")
    return legs


def _renumber_if_clash(legs: list[dict]) -> list[dict]:
    if len({leg["n"] for leg in legs}) != len(legs):
        for k, leg in enumerate(legs, 1):
            leg["n"] = str(k)
    return legs


# --------------------------------------------------------------------------------------------- plans
def plan_files(files: list[tuple[str, bytes]]) -> list[tuple[str, bytes]]:
    """(file name, bytes) of every plan, zips opened, in natural file-name order."""
    out = []
    for name, data in files:
        if data[:2] == b"PK":
            z = zipfile.ZipFile(io.BytesIO(data))
            for n in z.namelist():
                if n.lower().endswith(PLAN_EXT) and not n.startswith("__MACOSX"):
                    out.append((n, z.read(n)))
        else:
            out.append((name, data))
    out.sort(key=lambda x: [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", x[0])])
    return out


def parse_plans(files: list[tuple[str, bytes]]) -> tuple[list[dict], list[tuple[str, bytes]]]:
    """One leg per plan. Returns the legs and the plan files to keep with the tour (leg["plan"] = their name)."""
    legs, keep, errors = [], [], []
    for k, (name, data) in enumerate(plan_files(files), 1):
        base = PurePosixPath(name.replace("\\", "/")).name
        try:
            p = parse_plan(base, data)
        except PlanError as e:
            errors.append(f"{base}: {e}")
            continue
        w = p.get("wpts") or []
        if len(w) < 2:
            errors.append(f"{base}: fewer than two waypoints")
            continue
        fname = f"{k:03d} {base}"
        nm = round(sum(gc_nm((a["lat"], a["lon"]), (b["lat"], b["lon"])) for a, b in itertools.pairwise(w)))
        group = PurePosixPath(name.replace("\\", "/")).parent.name
        legs.append({"n": str(len(legs) + 1), "group": "" if group in ("", ".") else group,
                     "dep": w[0]["id"].upper(), "arr": w[-1]["id"].upper(),
                     "alts": [a for a in p.get("alternates") or []][:2], "notes": [],
                     "wpts": [{"id": x["id"], "lat": x["lat"], "lon": x["lon"]} for x in _thin(w[1:-1], MAX_WPTS)],
                     "nm": nm, "alt": p.get("cruise") or None, "plan": fname})
        keep.append((fname, data))
    if not legs:
        raise TourError("no readable flight plan" + (": " + "; ".join(errors[:3]) if errors else ""))
    return legs, keep


# ------------------------------------------------------------------------------------------- logbook
def from_flights(flights: list[dict]) -> list[dict]:
    """Logbook flights (already filtered: dates, not owned by another tour) -> legs, in take-off order."""
    fl = sorted((f for f in flights if f.get("dep") and f.get("arr")), key=lambda f: f.get("t") or "")
    if not fl:
        raise TourError("no flights in these dates (or they belong to another tour)")
    return [{"n": str(k), "group": f.get("date", "")[:7], "dep": f["dep"], "arr": f["arr"], "alts": [], "notes": [],
             "nm": f.get("nm") or None} for k, f in enumerate(fl, 1)]


# ------------------------------------------------------------------------------------------ one call
def parse_files(files: list[tuple[str, bytes]], airport: Airport, nearest: Nearest) -> tuple[str, list[dict], list]:
    """(kind, legs, plan files to keep) for what was sent."""
    kind = detect(files)
    if kind == "table":
        return kind, parse_rows(read_table(files[0][1])), []
    if kind == "kml":
        return kind, parse_kml(files[0][1], airport, nearest), []
    legs, keep = parse_plans(files)
    return kind, legs, keep
