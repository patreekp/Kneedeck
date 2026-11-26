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
