"""Tour files written into a folder (P6b-2), like the old EFB did in Logbook\\ and Tour\\:

    <folder>/Logbook/Logbook <name>.kmz     flown tracks (<name>: the active tour; legs numbered after it)
    <folder>/Logbook/logbook.csv            logbook backup
    <folder>/Tour/<name>.kmz                map of each tour (P6c-0: one file per tour)

The same files the Tour view downloads (`files()` is shared with the API). A background thread checks every
`INTERVAL` seconds, or at once when `kick()` is called (logbook received, tour imported, decision changed),
and rewrites the three files only when the tour, the decisions, the logbook or the settings changed.
"""

from __future__ import annotations

import datetime
import logging
import os
import threading
from pathlib import Path
from collections.abc import Callable

from . import export as tx

log = logging.getLogger("kneedeck.tour")
INTERVAL = 30


def files(tour, legs: list[dict], airport: Callable[[str], dict | None], name: str = "Tour",
          lang: str = "en", logbook: bool = True) -> dict[str, bytes]:
    """{kind: bytes} for "tour.kmz" and, when there is a logbook, "logbook.kmz" and "logbook.csv"."""
    pos = {}
    for leg in legs:
        for code in (leg["dep"], leg["arr"]):
            if code not in pos:
                a = airport(code)
                if a and a.get("lat") is not None:
                    pos[code] = (a["lat"], a["lon"], a.get("name", ""))
    out = {"tour.kmz": tx.kmz_bytes(tx.tour_kml(legs, pos, name, lang))}
    rows = tour.logbook_rows() if logbook else None
    if rows is not None:
        out["logbook.kmz"] = tx.kmz_bytes(tx.logbook_kml(legs, rows, f"Logbook {name}", lang))
        out["logbook.csv"] = tx.logbook_csv(rows)
    return out


def targets(folder: Path, name: str) -> dict[str, Path]:
    return {"logbook.kmz": folder / "Logbook" / f"Logbook {name}.kmz",
            "logbook.csv": folder / "Logbook" / "logbook.csv",
            "tour.kmz": folder / "Tour" / f"{name}.kmz"}


def _stamp(p: Path | None) -> tuple:
    if p is None:
        return ()
    out = []
    for q in (p, p.with_name(p.name + "-wal")):
        try:
            st = q.stat()
            out.append((st.st_mtime_ns, st.st_size))
        except OSError:
            out.append(None)
    return tuple(out)


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


class AutoExport:
    """`ctx()` returns (tours, enabled, options, legs_fn(tour), airport_fn, lang); kept as a callable so the settings
    and providers are read fresh at every check."""

    def __init__(self, ctx: Callable[[], tuple]):
        self.ctx = ctx
        self.status: dict = {"at": None, "files": [], "error": None}
        self._sig = None
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def signature(self) -> tuple | None:
        tours, enabled, opts, _, _, lang = self.ctx()
        folder = (opts.get("export_dir") or "").strip()
        ids = [x["id"] for x in tours.list()]
        if not enabled or not folder or not ids:
            return None
        from .tours import logbook_reader
        per = []
        for tid in ids:
            t = tours.get(tid)
            per.append((tid, t.name, _stamp(t.legs_path), _stamp(t.csv_path), _stamp(t.details_path),
                        _stamp(t.decisions_path), _stamp(t.dir / "meta.json")))
        lb = logbook_reader(tours)
        return (folder, lang, tours.active_id(), tuple(per), _stamp(lb.logbook_path()), tours.source(),
                _stamp(tours.own.index_path if tours.own is not None else None))

    def run_once(self, force: bool = False) -> dict:
        with self._lock:
            sig = self.signature()
            if sig is None:
                self._sig = None
                self.status = {"at": None, "files": [], "error": None, "off": True}
                return self.status
            if sig == self._sig and not force:
                return self.status
            tours, _, _, legs_fn, airport, lang = self.ctx()
            folder = Path(sig[0])
            try:
                written = []
                active = tours.active()
                for x in tours.list():                    # a map per tour (the active one below, with the logbook)
                    if active is not None and x["id"] == active.id:
                        continue
                    t = tours.get(x["id"])
                    blob = files(t, legs_fn(t), airport, t.name, lang, logbook=False)["tour.kmz"]
                    path = targets(folder, t.name)["tour.kmz"]
                    _write_atomic(path, blob)
                    written.append(str(path))
                from .tours import logbook_reader
                main = active or logbook_reader(tours)
                name = active.name if active else "Tour"
                data = files(main, legs_fn(active) if active else [], airport, name, lang)
                if not active:
                    data.pop("tour.kmz")
                paths = targets(folder, name)
                for kind, blob in data.items():
                    _write_atomic(paths[kind], blob)
                    written.append(str(paths[kind]))
                self.status = {"at": datetime.datetime.now().isoformat(timespec="seconds"),
                               "files": written, "error": None}
                log.info("tour files written to %s", folder)
            except Exception as e:
                self.status = {"at": datetime.datetime.now().isoformat(timespec="seconds"), "files": [],
                               "error": f"{type(e).__name__}: {e}"}
                log.warning("tour export to %s failed: %s", folder, e)
            self._sig = sig      # a failure is retried when something changes or with "Export now", not every 30 s
            return self.status

    # ---- background thread ----------------------------------------------------------------------
    def kick(self) -> None:
        self._wake.set()

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="kneedeck-tour-export", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.run_once()
            except Exception:
                log.exception("tour export check failed")
            self._wake.wait(INTERVAL)
            self._wake.clear()
