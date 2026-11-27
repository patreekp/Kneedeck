"""Combines the active navdata providers: priority order and fallback, merged search, radial/DME."""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

from ...core.geo import course, gc_nm, magnetic
from ...core.magvar import wmm_magvar
from ...core.navmodel import country_for_ident

if TYPE_CHECKING:
    from ..manager import ProviderManager

log = logging.getLogger(__name__)
_LATLON = re.compile(r"(-?\d+(?:\.\d+)?)\s*[,; ]\s*(-?\d+(?:\.\d+)?)")


class Navdata:
    def __init__(self, providers: ProviderManager):
        self.pm = providers

    def airport(self, icao: str) -> dict | None:
        icao = (icao or "").strip().upper()
        if not icao:
            return None
        a = self.pm.first("navdata", "airport", icao)
        if a is not None:
            a.setdefault("icao", icao)
            if not a.get("country"):
                a["country"] = country_for_ident(a.get("ident") or icao)
        return a

    def search(self, q: str, limit: int = 40) -> dict:
        """Results of every provider merged; on duplicates the higher-priority provider wins."""
        q = (q or "").strip()
        out: dict[str, list] = {"airports": [], "navaids": [], "atc": []}
        if len(q) < 2:
            return out
        seen: dict[str, set] = {k: set() for k in out}
        keys = {"airports": lambda a: a["icao"],
                "navaids": lambda n: (n["kind"], n["ident"], round(n["lat"], 1), round(n["lon"], 1)),
                "atc": lambda c: (c["name"], c["freq"])}
        for p in self.pm.active("navdata"):
            try:
                res = p.search(q, limit) or {}
            except Exception:
                log.exception("navdata %s: search failed", p.id)
                continue
            for k in out:
                for item in res.get(k) or []:
                    key = keys[k](item)
                    if key not in seen[k]:
                        seen[k].add(key)
                        if k == "airports" and not item.get("country"):
                            item["country"] = country_for_ident(item["icao"])
                        out[k].append(item)
        rank = _ranker(q)
        out["airports"].sort(key=lambda a: (rank(a["icao"], a.get("name"), a.get("city")), len(a["icao"]), a["icao"]))
        out["navaids"].sort(key=lambda n: (rank(n["ident"], n.get("name")), n["ident"]))
        return {k: v[:limit] for k, v in out.items()}

    def locate(self, q: str, near: tuple[float, float] | None = None) -> dict | None:
        """Ident (airport, VOR, NDB, waypoint) or "lat, lon" -> {lat, lon, desc}. `near` picks the closest."""
        q = (q or "").strip()
        m = _LATLON.fullmatch(q)
        if m:
            la, lo = float(m.group(1)), float(m.group(2))
            return {"lat": la, "lon": lo, "desc": f"{la:.4f}, {lo:.4f}"}
        up = q.upper()
        for p in self.pm.active("navdata"):
            try:
                hits = p.locate(up)
            except Exception:
                log.exception("navdata %s: locate failed", p.id)
                continue
            if hits:
                h = min(hits, key=lambda r: gc_nm(near, (r["lat"], r["lon"]))) if near else hits[0]
                return {"lat": h["lat"], "lon": h["lon"],
                        "desc": f"{up} {h['kind']}" + (f" · {h['name']}" if h.get("name") else "")}
        return None

    def magvar(self, lat: float, lon: float) -> float:
        """From the sources (sim data first), else from the World Magnetic Model."""
        mv = self.pm.first("navdata", "magvar", lat, lon)
        return mv if mv is not None else wmm_magvar(lat, lon)

    def radial(self, q: str = "", lat: float | None = None, lon: float | None = None,
               vor_ident: str = "", dest: str = "") -> dict:
        """Radial FROM and DME from the 3 closest VORs (or the given one); course and distance to `dest`."""
        if lat is not None and lon is not None:
            pt = {"lat": float(lat), "lon": float(lon), "desc": f"{float(lat):.4f}, {float(lon):.4f}"}
        else:
            pt = self.locate(q)
        if not pt:
            return {"error": "not_found", "q": q}
        la, lo = pt["lat"], pt["lon"]
        if vor_ident:
            stations = self.pm.first("navdata", "vors", ident=vor_ident.strip().upper()) or []
        else:
            stations = self.pm.first("navdata", "vors", la, lo, 180) or []
        vors = []
        for v in stations:
            brg = course((v["lat"], v["lon"]), (la, lo))   # from the VOR to the point = radial FROM
            vors.append({"id": v["id"], "name": v.get("name") or "", "freq": v["freq"], "dme_only": v["dme_only"],
                         "radial": None if v["dme_only"] else magnetic(brg, v.get("magvar") or 0),
                         "dme": gc_nm((v["lat"], v["lon"]), (la, lo), 1)})
        vors.sort(key=lambda v: v["dme"])
        vors = vors[:1] if vor_ident else vors[:3]
        to = None
        if dest:
            a = self.airport(dest)
            if a and a.get("lat") is not None:
                mv = a.get("magvar")
                to = {"id": a["icao"], "name": a.get("name", ""), "dist": gc_nm((la, lo), (a["lat"], a["lon"])),
                      "crs": magnetic(course((la, lo), (a["lat"], a["lon"])), mv if mv is not None else self.magvar(la, lo))}
        return {"point": pt, "vors": vors, "dest": to}

    def map_features(self, s: float, w: float, n: float, e: float, z: int, layers: set[str]) -> dict:
        return self.pm.first("navdata", "map_features", s, w, n, e, z, layers, capability="map") or {}

    def route_atc(self, points: list[tuple[float, float]], cruise_ft: float | None) -> list[dict]:
        return self.pm.first("navdata", "route_atc", points, cruise_ft, capability="airspaces") or []

    def route_airspaces(self, samples: list[tuple[float, float, float]]) -> list[dict]:
        return self.pm.first("navdata", "route_airspaces", samples, capability="airspaces") or []


def _ranker(q: str):
    up, low = q.upper(), q.lower()

    def rank(ident: str, *names: str | None) -> int:
        """exact code > code starts with > name/city equal > name starts with > contains"""
        if ident == up:
            return 0
        if ident.startswith(up):
            return 1
        ns = [(n or "").lower() for n in names]
        return 2 if low in ns else 3 if any(n.startswith(low) for n in ns) else 4

    return rank
