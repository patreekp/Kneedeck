"""Replay a flight of the Little Navmap logbook into the live hub (P4a): test the live link without a simulator."""

from __future__ import annotations

import datetime
import sqlite3
import threading
from pathlib import Path

from ...core.geo import course, gc_nm
from ..tour.export import gpx_points, unpack
from .hub import LiveHub

M_TO_FT = 3.28084


def _when(s: str | None) -> float | None:
    if not s:
        return None
    try:
        return datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def flights(logbook: Path, limit: int = 30) -> list[dict]:
    """Newest flights that have a recorded track."""
    con = sqlite3.connect("file:" + logbook.as_posix() + "?mode=ro", uri=True)
    try:
        rows = con.execute("""select logbook_id, departure_ident, destination_ident, departure_time from logbook
                              where aircraft_trail is not null order by departure_time desc limit ?""", (limit,)).fetchall()
    finally:
        con.close()
    return [{"id": r[0], "dep": r[1] or "", "arr": r[2] or "", "date": (r[3] or "")[:10]} for r in rows]


def track(logbook: Path, flight_id: int) -> list[dict]:
    """The flight's GPX trail as live states with time offsets: [{dt, lat, lon, alt, hdg, gs, vs, on_ground}]."""
    con = sqlite3.connect("file:" + logbook.as_posix() + "?mode=ro", uri=True)
    try:
        row = con.execute("select aircraft_trail, aircraft_name from logbook where logbook_id=?", (flight_id,)).fetchone()
    finally:
        con.close()
    if row is None:
        raise KeyError(flight_id)
    pts = gpx_points(unpack(row[0]))     # (when, lon, lat, alt_m)
    if len(pts) < 2:
        return []
    times = [_when(p[0]) for p in pts]
    if any(t is None for t in times):    # no timestamps: assume one point every 5 s
        times = [i * 5.0 for i in range(len(pts))]
    t0, ground = times[0], min(p[3] for p in pts) * M_TO_FT
    out = []
    for i, p in enumerate(pts):
        a_i, b_i = (i, i + 1) if i < len(pts) - 1 else (i - 1, i)     # segment leaving this point (last: arriving)
        a, b = pts[a_i], pts[b_i]
        dt = (times[b_i] - times[a_i]) or 1.0
        gs = gc_nm((a[2], a[1]), (b[2], b[1]), 3) / dt * 3600
        alt = p[3] * M_TO_FT
        out.append({"dt": times[i] - t0, "lat": p[2], "lon": p[1], "alt": round(alt),
                    "hdg": round(course((a[2], a[1]), (b[2], b[1])), 1), "gs": round(gs),
                    "vs": round((b[3] - a[3]) * M_TO_FT / dt * 60), "on_ground": gs < 40 and alt - ground < 300,
                    "aircraft": row[1] or ""})
    return out


class Replay:
    def __init__(self, hub: LiveHub):
        self.hub = hub
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.status: dict = {"running": False}

    def start(self, logbook: Path, flight_id: int, speed: float = 10.0) -> dict:
        pts = track(logbook, flight_id)
        if not pts:
            raise ValueError("this flight has no recorded track")
        self.stop()
        speed = max(1.0, min(float(speed), 120.0))
        self._stop = threading.Event()
        self.status = {"running": True, "flight": flight_id, "speed": speed, "points": len(pts), "at": 0}
        self._thread = threading.Thread(target=self._run, args=(pts, speed, self._stop), name="kneedeck-replay", daemon=True)
        self._thread.start()
        return self.status

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        self.status = dict(self.status, running=False)

    def _run(self, pts: list[dict], speed: float, stop: threading.Event) -> None:
        start = pts[0]["dt"]
        for i, p in enumerate(pts):
            if i:
                wait = (p["dt"] - pts[i - 1]["dt"]) / speed
                if stop.wait(min(max(wait, 0), 5)):
                    return
            st = {k: v for k, v in p.items() if k != "dt"}
            self.hub.publish(st, "replay")
            self.status = dict(self.status, at=i + 1, elapsed_s=round(p["dt"] - start))
        self.status = dict(self.status, running=False)
