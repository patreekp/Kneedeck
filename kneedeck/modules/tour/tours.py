"""Several tours (P6c-0): one folder each, at most one active; a logbook flight belongs to one tour only.

    <data>/tours/state.json          {"active": "<id>" | null}
    <data>/tours/<id>/meta.json      {"name", "created", "since", "periods": [[start, end|null], ...], "claims": [ids],
                                      "origin": {"kind": "csv|kmz|plans|logbook", "file": ...}}
    <data>/tours/<id>/tour.json      the legs (tour.json.bak: the list before the last import)
    <data>/tours/<id>/details.json   leg details (P6d)       decisions.json  landed-elsewhere decisions
    <data>/tours/<id>/plans/         plan files of the legs, when the tour was made from plans (P6c-2)

Which tour a flight belongs to (times in UTC, "YYYY-MM-DDTHH:MM:SSZ"):
1. a tour that claims it explicitly (made from the logbook, P6c-3);
2. else the tour that was active when it took off (its `periods`);
3. else a tour that asked, when it was created, to count the flights made before (`since` ≤ take-off < `created`;
   "all" = from the beginning); the oldest such tour wins.
A flight made while no tour was active, outside those windows, belongs to no tour.

The single tour of earlier versions (`<data>/tour/`) is moved here once, active, counting every earlier flight.
"""

from __future__ import annotations

import datetime
import json
import os
import shutil
import threading
from pathlib import Path

from ..checklists import store
from .core import Tour


def now() -> str:
    return datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Tours:
    def __init__(self, data_dir: Path, legacy_name=lambda: "Tour"):
        self.data_dir = data_dir
        self.root = data_dir / "tours"
        self.own = None                       # Kneedeck's own logbook, set by the app
        self.source = lambda: "lnm"           # progress source, set by the app
        self._metas: dict[str, dict] | None = None
        self._lock = threading.RLock()
        self._migrate(legacy_name)

    # ---- storage ---------------------------------------------------------------------------------
    def _write_json(self, path: Path, data) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)

    def metas(self) -> dict[str, dict]:
        with self._lock:
            if self._metas is None:
                out = {}
                if self.root.is_dir():
                    for d in sorted(self.root.iterdir()):
                        if d.is_dir() and store.ID_RE.fullmatch(d.name) and (d / "meta.json").is_file():
                            try:
                                out[d.name] = json.loads((d / "meta.json").read_text(encoding="utf-8"))
                            except (OSError, ValueError):
                                continue
                self._metas = out
            return self._metas

    def _save_meta(self, tid: str, meta: dict) -> None:
        with self._lock:
            self._write_json(self.root / tid / "meta.json", meta)
            self.metas()[tid] = meta

    def active_id(self) -> str | None:
        try:
            a = json.loads((self.root / "state.json").read_text(encoding="utf-8")).get("active")
        except (OSError, ValueError):
            return None
        return a if a in self.metas() else None

    def _set_active_id(self, tid: str | None) -> None:
        self._write_json(self.root / "state.json", {"active": tid})

    # ---- tours -----------------------------------------------------------------------------------
    def get(self, tid: str) -> Tour | None:
        if tid not in self.metas():
            return None
        t = Tour(self.root / tid, self.data_dir, tid)
        t.own, t.source = self.own, self.source
        t.owns = lambda f, tid=tid: self.owner(f) == tid
        t.name = self.metas()[tid].get("name") or tid
        return t

    def active(self) -> Tour | None:
        a = self.active_id()
        return self.get(a) if a else None

    def list(self) -> list[dict]:
        a = self.active_id()
        return [{"id": tid, "name": m.get("name") or tid, "active": tid == a, "created": m.get("created"),
                 "origin": m.get("origin") or {}} for tid, m in self.metas().items()]

    def create(self, name: str, legs: list[dict], *, activate: bool = True, since: str | None = None,
               claims: list[int] | None = None, origin: dict | None = None) -> str:
        """A new tour. `since`: count the flights made before, from this time ("all" = every one) - only those that
        belong to no other tour. `claims`: flights that belong to it whatever the time (made from the logbook)."""
        name = (name or "").strip() or "Tour"
        with self._lock:
            tid = store.free_id(self.root, name, set(self.metas()))
            t = Tour(self.root / tid, self.data_dir, tid)
            t.set_legs(legs)
            self._save_meta(tid, {"name": name, "created": now(), "since": since, "periods": [],
                                  "claims": sorted(set(claims or [])), "origin": origin or {}})
            if activate:
                self.activate(tid)
        return tid

    def activate(self, tid: str | None) -> None:
        """Make `tid` the active tour (the one active until now is paused); None pauses every tour."""
        with self._lock:
            if tid is not None and tid not in self.metas():
                raise KeyError(tid)
            cur, t = self.active_id(), now()
            if cur == tid:
                return
            if cur:
                m = self.metas()[cur]
                if m["periods"] and m["periods"][-1][1] is None:
                    m["periods"][-1][1] = t
                self._save_meta(cur, m)
            if tid:
                m = self.metas()[tid]
                m["periods"].append([t, None])
                self._save_meta(tid, m)
            self._set_active_id(tid)

    def rename(self, tid: str, name: str) -> None:
        with self._lock:
            m = self.metas()[tid]
            m["name"] = name.strip() or m["name"]
            self._save_meta(tid, m)

    def delete(self, tid: str) -> None:
        """Moved to `<data>/tours/.trash/<id>-<time>`; its flights become free again."""
        with self._lock:
            if self.active_id() == tid:
                self.activate(None)
            d = self.root / ".trash"
            d.mkdir(parents=True, exist_ok=True)
            os.replace(self.root / tid, d / f"{tid}-{datetime.datetime.now().strftime('%Y%m%d-%H%M%S')}")
            self.metas().pop(tid, None)

    # ---- which tour a flight belongs to --------------------------------------------------------------
    def owner(self, f: dict) -> str | None:
        metas, fid, t = self.metas(), f.get("id"), f.get("t") or ""
        for tid, m in metas.items():
            if fid in m.get("claims", ()):
                return tid
        if t:
            for tid, m in metas.items():
                for a, b in m.get("periods", ()):
                    if a <= t and (b is None or t < b):
                        return tid
            for tid, m in sorted(metas.items(), key=lambda x: x[1].get("created") or ""):
                since = m.get("since")
                if since and (since == "all" or since <= t) and t < (m.get("created") or ""):
                    return tid
        return None

    def free_flights(self, flights: list[dict]) -> list[dict]:
        return [f for f in flights if self.owner(f) is None]

    # ---- the single tour of earlier versions ---------------------------------------------------------
    def _migrate(self, legacy_name) -> None:
        old = self.data_dir / "tour"
        if self.metas() or not ((old / "tour.json").is_file() or (old / "tour.csv").is_file()):
            return
        name = legacy_name() or "Tour"
        tid = store.free_id(self.root, name, set())
        dst = self.root / tid
        dst.mkdir(parents=True, exist_ok=True)
        for f in ("tour.json", "tour.csv", "details.json", "decisions.json"):
            if (old / f).is_file():
                shutil.copy2(old / f, dst / f)
        t = now()
        self._save_meta(tid, {"name": name, "created": t, "since": "all", "periods": [[t, None]], "claims": [],
                              "origin": {"kind": "migrated"}})
        self._set_active_id(tid)
        os.replace(old, old.with_name("tour.old"))


def _probe_dir(data_dir: Path) -> Path:
    return data_dir / "tours" / "_none"


def logbook_reader(tours: Tours) -> Tour:
    """A tour-less reader of the logbooks (every flight, whatever tour it belongs to), for the logbook path,
    the replay list and the "from the logbook" import."""
    t = Tour(_probe_dir(tours.data_dir), tours.data_dir, "_none")
    t.own, t.source = tours.own, tours.source
    return t
