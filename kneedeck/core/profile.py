"""Vertical profile of a plan (DESIGN.md §10): samples along the route, the planned altitude, the terrain.

The route is sampled leg by leg on the great circle; every waypoint is a sample. The planned altitude is the lowest
of three lines: the en-route altitude (each waypoint's altitude in the plan, the cruise when it has none, straight
from one waypoint to the next), the climb from the departure elevation and the descent to the arrival elevation, at
the aircraft profile's rates (generic ones when the profile has none). Where the climb meets the en-route line is the
top of climb; where the descent leaves it, the top of descent.
"""

from __future__ import annotations

import math
from collections.abc import Callable

from .geo import course, destination, gc_point

MAX_SAMPLES = 500
MIN_STEP_NM = 0.25
DEFAULT_CLIMB_FPM = 500
DEFAULT_CLIMB_KT = 90         # when the profile has no climb speed and no cruise TAS
DESCENT_DEG = 3.0             # when the profile has no descent rate: the usual 3° path
FT_PER_NM = 6076.12
CORRIDOR_STEP_NM = 1.0        # the safe-level corridor is sampled on a grid of about 1 NM
CORRIDOR_MAX_POINTS = 6000


def step_nm(total_nm: float) -> float:
    return max(MIN_STEP_NM, total_nm / MAX_SAMPLES)


def sample_route(wpts: list[dict], step: float) -> tuple[list[tuple[float, float]], list[float], list[int]]:
    """(points, distance of each point from the start in NM, index of each waypoint's sample).
    `wpts` are the plan's legs (plan_legs): lat, lon, total."""
    pts, dist, at = [(wpts[0]["lat"], wpts[0]["lon"])], [0.0], [0]
    for i in range(1, len(wpts)):
        a, b = (wpts[i - 1]["lat"], wpts[i - 1]["lon"]), (wpts[i]["lat"], wpts[i]["lon"])
        d0, d1 = wpts[i - 1]["total"] or 0.0, wpts[i]["total"] or 0.0
        n = max(1, math.ceil((d1 - d0) / step))
        for k in range(1, n + 1):
            pts.append(b if k == n else gc_point(a, b, k / n))
            dist.append(d0 + (d1 - d0) * k / n)
        at.append(len(pts) - 1)
    return pts, dist, at


def corridor(legs: list[dict], half_nm: float) -> list[list[tuple[float, float]]]:
    """For each leg, a grid of points covering half_nm on each side of its track (DESIGN.md §10: safe level)."""
    total = legs[-1]["total"] or 0.0
    across = max(0, round(half_nm / CORRIDOR_STEP_NM))
    width = 2 * across + 1
    step = max(CORRIDOR_STEP_NM, total * width / CORRIDOR_MAX_POINTS)
    out = []
    for i in range(1, len(legs)):
        a, b = (legs[i - 1]["lat"], legs[i - 1]["lon"]), (legs[i]["lat"], legs[i]["lon"])
        n = max(1, math.ceil(((legs[i]["total"] or 0) - (legs[i - 1]["total"] or 0)) / step))
        brg = course(a, b) if a != b else 0.0
        grid = []
        for k in range(n + 1):
            c = gc_point(a, b, k / n)
            grid.append(c)
            for j in range(1, across + 1):
                off = half_nm * j / across
                grid += [destination(c[0], c[1], brg + 90, off), destination(c[0], c[1], brg - 90, off)]
        out.append(grid)
    return out


def enroute_alts(plan: dict) -> list[float | None]:
    """En-route altitude at each waypoint: its altitude in the plan, else the cruise; the two airports take the
    altitude of their neighbour (their own is the field elevation). None when the plan says nothing."""
    w, cruise = plan["wpts"], plan.get("cruise") or 0
    out: list[float | None] = [float(p.get("alt") or cruise) or None for p in w]
    if len(w) > 2:
        out[0], out[-1] = out[1], out[-2]
    else:
        out[0] = out[-1] = float(cruise) or None
    return out


def gradients(perf: dict | None) -> dict:
    """Climb and descent in ft per NM from an aircraft profile (climb_fpm, climb_kt, descent_fpm, descent_kt,
    tas); `defaults` lists what was missing and filled with generic values."""
    p, defaults = perf or {}, []
    tas = p.get("tas") or 0
    c_fpm = p.get("climb_fpm") or 0
    if not c_fpm:
        c_fpm = DEFAULT_CLIMB_FPM
        defaults.append("climb_fpm")
    c_kt = p.get("climb_kt") or (round(tas * 0.8) if tas else 0)
    if not p.get("climb_kt"):
        defaults.append("climb_kt")
    c_kt = c_kt or DEFAULT_CLIMB_KT
    d_fpm, d_kt = p.get("descent_fpm") or 0, p.get("descent_kt") or tas
    if d_fpm and d_kt:
        d_grad = d_fpm / (d_kt / 60)
    else:
        d_grad = FT_PER_NM * math.tan(math.radians(DESCENT_DEG))
        defaults.append("descent")
    return {"climb_fpm": c_fpm, "climb_kt": c_kt, "climb": round(c_fpm / (c_kt / 60), 1),
            "descent_fpm": d_fpm or None, "descent_kt": d_kt or None, "descent": round(d_grad, 1), "defaults": defaults}


def build(plan: dict, legs: list[dict], dep_elev: float | None, arr_elev: float | None, margin: float,
          elevations: Callable[[list[tuple[float, float]]], list[float | None]], perf: dict | None = None,
          airspaces: Callable[[list[tuple[float, float, float]]], list[dict]] | None = None,
          corridor_nm: float = 5.0) -> dict:
    """The profile the client draws.
    pts   [[distance nm, terrain ft or null, planned ft or null]]
    ll    [[lat, lon]] of each sample (to show a point of the profile on the map)
    wpts  [{id, type, d, alt}]
    legs  [{from, to, d0, d1, max, at, cmax, safe}]   highest terrain on each leg's track and where; highest terrain
                                          in the corridor of corridor_nm each side (cmax) and the safe level: cmax +
                                          margin, rounded up to 100 ft (null without terrain)
    toc, tod  {d, alt} or null            top of climb, top of descent
    perf  the climb and descent used (gradients())
    asp   [{name, kind, group, lo, hi, lo_ft, hi_ft, d0, d1}]   airspaces crossed, from the navdata (may be empty)
    low   [[d0, d1]]                      planned altitude less than `margin` above the terrain, outside the
                                          first and last part of the climb and descent (below `margin` there)"""
    total = legs[-1]["total"] or 0.0
    pts, dist, at = sample_route(legs, step_nm(total))
    terr = elevations(pts)
    w = plan["wpts"]
    dep = float(dep_elev if dep_elev is not None else (w[0].get("alt") or 0))
    arr = float(arr_elev if arr_elev is not None else (w[-1].get("alt") or 0))
    g = gradients(perf)
    ea = enroute_alts(plan)
    alt: list[float | None] = [None] * len(pts)
    phase: list[str] = [""] * len(pts)
    for i in range(1, len(at)):
        a, b = ea[i - 1], ea[i]
        if a is None or b is None:
            continue
        s0, s1 = at[i - 1], at[i]
        for k in range(s0, s1 + 1):
            f = (dist[k] - dist[s0]) / ((dist[s1] - dist[s0]) or 1)
            cand = ((a + (b - a) * f, "cruise"), (dep + g["climb"] * dist[k], "climb"),
                    (arr + g["descent"] * (total - dist[k]), "descent"))
            alt[k], phase[k] = min(cand)

    toc = tod = None
    for k in range(len(pts)):
        if alt[k] is None:
            continue
        if toc is None and phase[k] != "climb":
            toc = {"d": round(dist[k], 1), "alt": round(alt[k])}
        if phase[k] == "descent" and tod is None and toc is not None:
            tod = {"d": round(dist[k], 1), "alt": round(alt[k])}
    if toc and toc["d"] <= 0:
        toc = None

    grids = corridor(legs, corridor_nm) if any(v is not None for v in terr) else []
    flat = [p for g_ in grids for p in g_]
    cel = elevations(flat) if flat else []
    out_legs, o = [], 0
    for i in range(1, len(at)):
        seg = [(terr[k], dist[k]) for k in range(at[i - 1], at[i] + 1) if terr[k] is not None]
        top = max(seg, default=None)
        n = len(grids[i - 1]) if grids else 0
        cvals = [v for v in cel[o:o + n] if v is not None] + [v for v, _ in seg]
        o += n
        cmax = max(cvals, default=None)
        out_legs.append({"from": legs[i - 1]["id"], "to": legs[i]["id"], "d0": round(dist[at[i - 1]], 1),
                         "d1": round(dist[at[i]], 1), "max": round(top[0]) if top else None,
                         "at": round(top[1], 1) if top else None, "cmax": None if cmax is None else round(cmax),
                         "safe": None if cmax is None else int(math.ceil((cmax + margin) / 100) * 100)})

    # near the two airports the aircraft is low by definition: check from `margin` above the departure on
    first, last = margin / g["climb"], total - margin / g["descent"]
    low, start = [], None
    for k in range(len(pts)):
        bad = (first <= dist[k] <= last and terr[k] is not None and alt[k] is not None and alt[k] - terr[k] < margin)
        if bad and start is None:
            start = dist[k]
        if start is not None and (not bad or k == len(pts) - 1):
            low.append([round(start, 1), round(dist[k], 1)])
            start = None

    asp = []
    if airspaces is not None:
        top_alt = max((a for a in alt if a is not None), default=0) + 3000
        try:
            asp = [a for a in airspaces([(p[0], p[1], d) for p, d in zip(pts, dist, strict=True)]) or []
                   if a["lo_ft"] <= top_alt]
        except Exception:   # airspaces are a nice extra: never break the profile
            asp = []

    return {"nm": round(total, 1), "margin": margin, "corridor": corridor_nm,
            "terrain": any(v is not None for v in terr),
            "pts": [[round(d, 2), None if t is None else round(t), None if a is None else round(a)]
                    for d, t, a in zip(dist, terr, alt, strict=True)],
            "ll": [[round(a, 4), round(b, 4)] for a, b in pts],
            "wpts": [{"id": p["id"], "type": p.get("type") or "", "d": round(dist[at[i]], 1),
                      "alt": None if alt[at[i]] is None else round(alt[at[i]])} for i, p in enumerate(legs)],
            "legs": out_legs, "toc": toc, "tod": tod, "perf": g, "asp": asp, "low": low}
