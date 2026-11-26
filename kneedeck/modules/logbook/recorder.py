"""Kneedeck's own logbook (P4d): flights recorded from the live link, without Little Navmap.

Phases, from the live states (replays are not recorded):
    parked  -> taxi        on the ground and moving (GS > TAXI_KT): block off, departure = nearest airport
    taxi    -> airborne    off the ground (two states in a row): takeoff time
    airborne-> landed      on the ground: landing time (airborne again within TOUCH_GO_S: touch and go, same flight)
    landed  -> parked      stopped (GS < STOP_KT) for STOP_S, or no data for LOST_S: block on, arrival = nearest airport,
                           the flight is saved
A flight with no takeoff (taxi and back) is not saved. With no data for LOST_S while airborne, the flight is saved as
"incomplete" (sim closed or crashed in the air).

Storage: <data>/logbook/flights.json (summaries, newest last) and <data>/logbook/tracks/<id>.json (points).
"""

from __future__ import annotations

import datetime
import json
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path

from ...core.geo import gc_nm
import itertools

TAXI_KT, STOP_KT = 5, 2
STOP_S, TOUCH_GO_S, LOST_S = 60, 60, 600
POINT_S = 5                     # one track point every 5 s at most (plus every change of phase)


def _iso(t: float) -> str:
    return datetime.datetime.fromtimestamp(t, datetime.UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


class Recorder:
    def __init__(self, data_dir: Path, nearest: Callable[[float, float], dict | None]):
        """`nearest(lat, lon)` -> {"icao", "name", "lat", "lon"} of the closest airport, or None."""
        self.dir = data_dir / "logbook"
        self.nearest = nearest
        self.lock = threading.Lock()
        self.phase = "parked"
        self.cur: dict | None = None
        self.active_plan: Callable[[], str | None] = lambda: None       # set by the app
        self.track: list[list] = []
        self._ground_since: float | None = None
        self._still_since: float | None = None
        self._air_count = 0
        self._last_t = 0.0
        self._last_pt = 0.0

    # ---- storage --------------------------------------------------------------------------------------
    @property
    def index_path(self) -> Path:
        return self.dir / "flights.json"

    def flights(self) -> list[dict]:
        try:
            return json.loads(self.index_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def track_of(self, fid: int) -> list[list]:
        try:
            return json.loads((self.dir / "tracks" / f"{fid}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def _write(self, path: Path, data) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, path)

    def delete(self, fid: int) -> bool:
        with self.lock:
            fl = self.flights()
            keep = [f for f in fl if f["id"] != fid]
            if len(keep) == len(fl):
                return False
            self._write(self.index_path, keep)
            (self.dir / "tracks" / f"{fid}.json").unlink(missing_ok=True)
            return True

    # ---- state machine -----------------------------------------------------------------------------
    def status(self) -> dict:
        c = self.cur
        return {"phase": self.phase, "dep": c and c.get("dep"), "off": c and c.get("block_off"),
                "takeoff": c and c.get("takeoff"), "points": len(self.track)}

    def feed(self, st: dict) -> dict | None:
        """One live state. Returns the flight when one is saved."""
        if st.get("src") == "replay":
            return None
        with self.lock:
            t = st.get("t") or time.time()
            saved = None
            if self.cur and t - self._last_t > LOST_S:          # data came back after a long gap
                saved = self._finish(self._last_t, lost=self.phase != "landed")
            self._last_t = t
            ground, gs = bool(st.get("on_ground")), float(st.get("gs") or 0)
            if self.phase == "parked":
                if ground and gs > TAXI_KT:
                    self._start(st, t)
                elif not ground:                                 # first seen already flying (sim started in the air)
                    self._start(st, t)
                    self.phase, self.cur["takeoff"] = "airborne", None
            elif self.phase == "taxi":
                self._air_count = 0 if ground else self._air_count + 1
                if self._air_count >= 2:
                    self.phase, self.cur["takeoff"] = "airborne", _iso(t)
                elif ground and gs < STOP_KT:
                    self._still_since = self._still_since or t
                    if t - self._still_since > STOP_S * 5:       # parked again without taking off: not a flight
                        self._reset()
                else:
                    self._still_since = None
            elif self.phase == "airborne":
                if ground:
                    self.phase, self._ground_since = "landed", t
                    self.cur["landing"] = _iso(t)
                    self.cur["landings"] = self.cur.get("landings", 0) + 1
            elif self.phase == "landed":
                if not ground and t - (self._ground_since or t) < TOUCH_GO_S:
                    self.phase = "airborne"                      # touch and go
                elif ground and gs < STOP_KT:
                    self._still_since = self._still_since or t
                    if t - self._still_since >= STOP_S:
                        saved = self._finish(t)
                else:
                    self._still_since = None
            if self.cur is not None and self.phase != "parked":
                self._point(st, t)
            return saved

    def tick(self, now: float | None = None) -> dict | None:
        """Called now and then: closes a flight whose data stopped (sim closed)."""
        with self.lock:
            now = now or time.time()
            if self.cur and now - self._last_t > LOST_S:
                return self._finish(self._last_t, lost=self.phase != "landed")
            return None

    def _start(self, st: dict, t: float) -> None:
        apt = self.nearest(st["lat"], st["lon"]) or {}
        self.cur = {"dep": apt.get("icao") or "", "dep_name": apt.get("name") or "", "block_off": _iso(t),
                    "aircraft": st.get("aircraft") or "", "src": st.get("src") or ""}
        try:
            plan = self.active_plan()           # the plan active at block off, whatever its source (P7: flights tab)
        except Exception:
            plan = None
        if plan:
            self.cur["plan"] = plan
        self.track, self.phase = [], "taxi"
        self._air_count, self._still_since, self._last_pt = 0, None, 0.0

    def _point(self, st: dict, t: float) -> None:
        prev = self.track[-1] if self.track else None
        if prev and t - self._last_pt < POINT_S and (prev[4] == bool(st.get("on_ground"))):
            return
        self.track.append([round(t, 1), round(st["lat"], 6), round(st["lon"], 6), round(st.get("alt") or 0),
                           bool(st.get("on_ground"))])
        self._last_pt = t

    def _finish(self, t: float, lost: bool = False) -> dict | None:
        cur, track = self.cur, self.track
        self._reset()
        if not cur or (not cur.get("takeoff") and not cur.get("landing")):
            return None                                          # never flew
        last = track[-1] if track else None
        apt = (self.nearest(last[1], last[2]) if last else None) or {}
        dist = sum(gc_nm((a[1], a[2]), (b[1], b[2]), 3) for a, b in itertools.pairwise(track) if not (a[4] and b[4]))
        fl = self.flights()
        fid = max((f["id"] for f in fl), default=0) + 1
        cur.update(id=fid, arr="" if lost and not cur.get("landing") else apt.get("icao") or "",
                   arr_name=apt.get("name") or "", block_on=_iso(t), nm=round(dist), incomplete=lost,
                   points=len(track))
        self._write(self.dir / "tracks" / f"{fid}.json", track)
        self._write(self.index_path, [*fl, cur])
        return cur

    def _reset(self) -> None:
        self.cur, self.track, self.phase = None, [], "parked"
        self._ground_since = self._still_since = None
        self._air_count = 0
