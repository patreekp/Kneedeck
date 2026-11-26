"""Queue of chart jobs (P5a): one entry per airport, kept in <data>/state/chartjobs.json.

States: queued -> running -> done | nodata (the sim doesn't have the airport) | error.
Automatic requests never repeat an airport that has an entry (an error is retried after a day);
the tablet's "Generate charts" button always queues it again.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

STALE_S = 3 * 3600          # a running job with no news for this long goes back to the queue
RETRY_ERROR_S = 24 * 3600


class ChartJobs:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.RLock()

    def _load(self) -> dict:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save(self, d: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def all(self) -> dict:
        with self._lock:
            return self._load()

    def get(self, icao: str) -> dict | None:
        return self.all().get(icao.upper())

    def enqueue(self, icao: str, provider: str, force: bool = False) -> bool:
        icao = icao.upper()
        with self._lock:
            d = self._load()
            j = d.get(icao)
            if j and j["state"] in ("queued", "running"):
                return True
            if j and not force and not (j["state"] == "error" and time.time() - j["t"] > RETRY_ERROR_S):
                return False
            d[icao] = {"state": "queued", "provider": provider, "t": time.time(), "message": "", "host": ""}
            self._save(d)
            return True

    def claim(self, provider: str, host: str = "") -> str | None:
        """The oldest queued airport of this provider, now running for `host`."""
        with self._lock:
            d, now = self._load(), time.time()
            for j in d.values():
                if j["state"] == "running" and now - j["t"] > STALE_S:
                    j["state"] = "queued"
            todo = sorted((j["t"], k) for k, j in d.items() if j["state"] == "queued" and j["provider"] == provider)
            if not todo:
                self._save(d)
                return None
            icao = todo[0][1]
            d[icao].update(state="running", t=now, host=host, message="")
            self._save(d)
            return icao

    def update(self, icao: str, state: str | None = None, message: str | None = None, **extra) -> dict | None:
        with self._lock:
            d = self._load()
            j = d.get(icao.upper())
            if j is None:
                return None
            if state:
                j["state"] = state
            if message is not None:
                j["message"] = message
            j.update(extra, t=time.time())
            self._save(d)
            return j

    def remove(self, icao: str) -> None:
        with self._lock:
            d = self._load()
            if d.pop(icao.upper(), None) is not None:
                self._save(d)
