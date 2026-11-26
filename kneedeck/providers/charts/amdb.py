"""Airport layout from amdbgen's AMDB GeoJSON (P4c): runways, taxiways, aprons, buildings, guidance lines,
holding points, stands, thresholds, trimmed to what the tablet draws under the live aircraft.

amdbgen writes <root>/build/<ICAO>/{manifest.json, <layer>.geojson} next to its PDF folder (<root>/carte), so
a chart folder ".../amdbgen/carte" also gives ".../amdbgen/build".
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

log = logging.getLogger("kneedeck.charts.amdb")

# output key -> (AMDB layer, name property)
POLYS = {"rwy": ("runwayelement", "idrwy"), "twy": ("taxiwayelement", "idlin"), "apron": ("apronelement", "idapron"),
         "bldg": ("verticalpolygonalstructure", "name")}
LINES = {"guide": ("taxiwayguidanceline", "idlin"), "hold": ("taxiwayholdingposition", "idrwy")}
POINTS = {"stand": ("parkingstandlocation", "idstd"), "thr": ("runwaythreshold", "idthr")}


def build_dirs(chart_folders: list[Path]) -> list[Path]:
    out = []
    for f in chart_folders:
        for d in (f / "build", f.parent / "build", f):
            if d not in out:
                out.append(d)
    return out


def find(chart_folders: list[Path], icao: str) -> Path | None:
    icao = icao.upper()
    for d in build_dirs(chart_folders):
        p = d / icao
        if (p / "manifest.json").is_file():
            return p
    return None


def _ll(c) -> list[float]:
    return [round(c[1], 6), round(c[0], 6)]          # GeoJSON lon,lat -> lat,lon for Leaflet


def _features(d: Path, layer: str) -> list[dict]:
    p = d / f"{layer}.geojson"
    if not p.is_file():
        return []
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("features") or []
    except (OSError, ValueError):
        log.warning("unreadable %s", p)
        return []


def _polys(geom: dict) -> list:
    if not geom:
        return []
    if geom["type"] == "Polygon":
        return [[[_ll(c) for c in ring] for ring in geom["coordinates"]]]
    if geom["type"] == "MultiPolygon":
        return [[[_ll(c) for c in ring] for ring in poly] for poly in geom["coordinates"]]
    return []


def _lines(geom: dict) -> list:
    if not geom:
        return []
    if geom["type"] == "LineString":
        return [[_ll(c) for c in geom["coordinates"]]]
    if geom["type"] == "MultiLineString":
        return [[_ll(c) for c in line] for line in geom["coordinates"]]
    return []


def layout(d: Path) -> dict:
    man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    bb = man.get("bbox") or []
    out: dict = {"icao": man.get("icao") or d.name, "name": man.get("name") or "", "elev": man.get("elevation_ft"),
                 "arp": man.get("arp"), "bbox": [[bb[1], bb[0]], [bb[3], bb[2]]] if len(bb) == 4 else None,
                 "generator": man.get("generator") or ""}
    for key, (layer, prop) in POLYS.items():
        out[key] = [{"n": (f.get("properties") or {}).get(prop) or "", "p": poly}
                    for f in _features(d, layer) for poly in _polys(f.get("geometry"))]
    for key, (layer, prop) in LINES.items():
        out[key] = [{"n": (f.get("properties") or {}).get(prop) or "", "p": line}
                    for f in _features(d, layer) for line in _lines(f.get("geometry"))]
    for key, (layer, prop) in POINTS.items():
        out[key] = []
        for f in _features(d, layer):
            g = f.get("geometry") or {}
            if g.get("type") == "Point":
                pr = f.get("properties") or {}
                out[key].append({"n": pr.get(prop) or "", "p": _ll(g["coordinates"]), "brg": pr.get("brngtrue")})
    return out
