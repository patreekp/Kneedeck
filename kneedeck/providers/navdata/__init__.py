"""Navdata providers: airports, runways, frequencies, navaids, airspaces (DESIGN.md §3.2).

Every method may return None (or empty lists) when the provider doesn't have the data; the
`Navdata` service then asks the next provider in priority order. Data shapes: core/navmodel.py.
"""

from __future__ import annotations

from ..base import Provider

# capabilities a navdata provider can declare
CAPS = ("airports", "runways", "frequencies", "ils", "approaches", "navaids", "waypoints", "airspaces", "search", "map")


class NavdataProvider(Provider):
    kind = "navdata"

    def airport(self, icao: str) -> dict | None:
        """Airport dict (core/navmodel.py) or None."""
        return None

    def search(self, q: str, limit: int) -> dict:
        """{"airports": [...], "navaids": [...], "atc": [...]}"""
        return {"airports": [], "navaids": [], "atc": []}

    def locate(self, ident: str) -> list[dict]:
        """Every object with this ident: [{lat, lon, kind, name}] (kind: airport, VOR, NDB, waypoint)."""
        return []

    def vors(self, lat: float | None = None, lon: float | None = None, radius_nm: float = 180,
             ident: str | None = None) -> list[dict]:
        """VOR/DME stations near a point, or by ident: [{id, name, lat, lon, freq, magvar, dme_only}]"""
        return []

    def magvar(self, lat: float, lon: float) -> float | None:
        """Magnetic variation (deg, east positive) at a point, if the provider knows it."""
        return None

    def map_features(self, s: float, w: float, n: float, e: float, z: int, layers: set[str]) -> dict | None:
        """Objects in the visible box for the map: {apt, vor, ndb, wpt, asp, capped}."""
        return None

    def route_atc(self, points: list[tuple[float, float]], cruise_ft: float | None) -> list[dict] | None:
        """ATC sectors crossed by a route, in order: [{name, freq, fir, country, nm}]."""
        return None

    def route_airspaces(self, samples: list[tuple[float, float, float]]) -> list[dict] | None:
        """Controlled (class A-D) and special use airspaces crossed by a route sampled as (lat, lon, distance NM),
        for the vertical profile: [{name, kind, group, lo, hi, lo_ft, hi_ft, d0, d1}], one entry per crossing."""
        return None
