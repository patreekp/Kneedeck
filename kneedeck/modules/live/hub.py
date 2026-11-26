"""Live link hub (DESIGN.md §3.4, P4a): the latest aircraft state, handed to every client as Server-Sent Events.

Sources publish a normalized state (any thread):
    lat, lon        degrees
    alt             ft MSL          agl  ft above ground (optional)
    hdg             degrees true    trk  ground track, degrees true (optional)
    gs              kt              ias  kt (optional)        vs  ft/min
    on_ground       bool            sim_time  ISO time in the simulator (optional)
The hub adds `t` (server time, epoch seconds) and `src` (agent host, "replay", ...).
"""

from __future__ import annotations

import math
import threading
import time

STALE_S = 10          # no update for this long: the client shows "no live data"
FIELDS = {"lat": float, "lon": float, "alt": float, "agl": float, "hdg": float, "trk": float, "gs": float,
          "ias": float, "vs": float, "on_ground": bool, "sim_time": str, "aircraft": str}


class LiveError(ValueError):
    pass


def normalize(raw: dict) -> dict:
    out = {}
    for k, typ in FIELDS.items():
        v = raw.get(k)
        if v is None or v == "":
            continue
        try:
            v = typ(v) if typ is not bool else bool(v)
        except (TypeError, ValueError) as e:
            raise LiveError(f"{k}: {e}") from e
        if typ is float and not math.isfinite(v):
            raise LiveError(f"{k}: not a number")
        out[k] = v
    if "lat" not in out or "lon" not in out:
        raise LiveError("lat and lon are required")
    if not (-90 <= out["lat"] <= 90 and -180 <= out["lon"] <= 180):
        raise LiveError("position out of range")
    for k in ("hdg", "trk"):
        if k in out:
            out[k] %= 360
    out.setdefault("on_ground", False)
    return out


class LiveHub:
    def __init__(self):
        self._cond = threading.Condition()
        self._state: dict | None = None
        self.version = 0
        self.listeners: list = []      # called with every published state (e.g. the logbook recorder)

    def publish(self, raw: dict, src: str) -> dict:
        st = normalize(raw)
        st["t"] = round(time.time(), 2)
        st["src"] = src[:64]
        with self._cond:
            self._state = st
            self.version += 1
            self._cond.notify_all()
        for fn in self.listeners:
            try:
                fn(st)
            except Exception:
                import logging
                logging.getLogger("kneedeck.live").exception("live listener failed")
        return st

    def clear(self) -> None:
        with self._cond:
            self._state = None
            self.version += 1
            self._cond.notify_all()

    def state(self) -> dict | None:
        """The latest state, or None when nothing came for STALE_S seconds."""
        st = self._state
        if st is None or time.time() - st["t"] > STALE_S:
            return None
        return st

    def wait(self, version: int, timeout: float) -> int:
        """Block until the version differs from `version` (or timeout); returns the current version."""
        with self._cond:
            self._cond.wait_for(lambda: self.version != version, timeout)
            return self.version
