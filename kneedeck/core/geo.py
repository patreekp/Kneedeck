"""Geodesy helpers (spherical earth, nautical miles, degrees)."""

from __future__ import annotations

import math

EARTH_NM = 3440.065


def gc_nm(a: tuple[float, float], b: tuple[float, float], nd: int | None = None) -> float:
    """Great-circle distance between (lat, lon) points, in NM."""
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return round(2 * EARTH_NM * math.asin(math.sqrt(min(1.0, h))), nd)


def course(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Initial true course from a to b, degrees 0-360."""
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    y = math.sin(lo2 - lo1) * math.cos(la2)
    x = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(lo2 - lo1)
    return math.degrees(math.atan2(y, x)) % 360


def magnetic(true_deg: float, magvar_east: float | None) -> str | None:
    """True heading -> magnetic, formatted "001".."360". None when the variation is unknown."""
    if magvar_east is None:
        return None
    deg = int((true_deg - magvar_east) % 360 + 0.5) % 360   # half up: 148.5 -> 149 (round() would give 148)
    return f"{deg or 360:03d}"


def point_in_polygon(lon: float, lat: float, poly: list[tuple[float, float]]) -> bool:
    ins, j = False, len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi:
            ins = not ins
        j = i
    return ins


def simplify(pts: list[tuple[float, float]], tol: float) -> list[tuple[float, float]]:
    """Douglas-Peucker in degrees: drops points that would not be visible at this zoom."""
    if len(pts) < 4 or tol <= 0:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (x1, y1), (x2, y2) = pts[a], pts[b]
        dx, dy = x2 - x1, y2 - y1
        l2 = dx * dx + dy * dy or 1e-18
        best, idx = 0.0, None
        for i in range(a + 1, b):
            x, y = pts[i]
            t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / l2))
            d = (x - x1 - t * dx) ** 2 + (y - y1 - t * dy) ** 2
            if d > best:
                best, idx = d, i
        if idx is not None and best > tol * tol:
            keep[idx] = True
            stack += [(a, idx), (idx, b)]
    return [p for p, k in zip(pts, keep, strict=False) if k]


def bbox_around(lat: float, lon: float, radius_nm: float) -> tuple[float, float, float, float]:
    """(south, west, north, east) box containing a circle of radius_nm."""
    dlat = radius_nm / 60.0
    dlon = dlat / max(0.2, math.cos(math.radians(lat)))
    return lat - dlat, lon - dlon, lat + dlat, lon + dlon


def gc_point(a: tuple[float, float], b: tuple[float, float], f: float) -> tuple[float, float]:
    """The point at fraction f (0..1) of the great circle from a to b, as (lat, lon)."""
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    d = 2 * math.asin(math.sqrt(min(1.0, math.sin((la2 - la1) / 2) ** 2
                                     + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2)))
    if d < 1e-12:
        return a
    k1, k2 = math.sin((1 - f) * d) / math.sin(d), math.sin(f * d) / math.sin(d)
    x = k1 * math.cos(la1) * math.cos(lo1) + k2 * math.cos(la2) * math.cos(lo2)
    y = k1 * math.cos(la1) * math.sin(lo1) + k2 * math.cos(la2) * math.sin(lo2)
    z = k1 * math.sin(la1) + k2 * math.sin(la2)
    return math.degrees(math.atan2(z, math.hypot(x, y))), math.degrees(math.atan2(y, x))


def destination(lat: float, lon: float, brg_deg: float, dist_nm: float) -> tuple[float, float]:
    """The point at dist_nm on the initial true course brg_deg from (lat, lon)."""
    la1, lo1, b, d = math.radians(lat), math.radians(lon), math.radians(brg_deg), dist_nm / EARTH_NM
    la2 = math.asin(math.sin(la1) * math.cos(d) + math.cos(la1) * math.sin(d) * math.cos(b))
    lo2 = lo1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(la1), math.cos(d) - math.sin(la1) * math.sin(la2))
    return math.degrees(la2), (math.degrees(lo2) + 540) % 360 - 180
