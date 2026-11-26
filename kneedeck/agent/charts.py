"""Chart worker of the agent (P5a): asks the server for airports to make charts for and runs amdbgen for them.

amdbgen needs the simulator's data, so this runs on the simulator PC. The server says which airport, which code
the sim uses for it, which PDFs it already has, and optionally where amdbgen and its work folder are.
"""

from __future__ import annotations

import contextlib
import json
import logging
import socket
import threading
import time
import urllib.parse
from pathlib import Path

from . import amdbgen
from .core import Agent, AgentError

log = logging.getLogger("kneedeck.agent.charts")
POLL = 20


class ChartWorker:
    def __init__(self, agent: Agent):
        self.agent = agent
        self.state, self.detail = "starting", ""
        self._stop = threading.Event()

    def text(self) -> str:
        return {"idle": "Charts: nothing to do",
                "busy": "Charts: " + self.detail,
                "no_exe": "Charts: amdbgen not installed here (AMDB Bridge)",
                "off": "Charts: amdbgen is not set to run on this PC",
                "error": "Charts: " + self.detail}.get(self.state, "Charts: starting")

    def stop(self) -> None:
        self._stop.set()

    def _post(self, path: str, obj: dict):
        return self.agent._request("POST", path, json.dumps(obj).encode(), {"Content-Type": "application/json"}, timeout=15)

    def step(self) -> bool:
        """One job, if the server has one. True when a job was handled (ask again at once)."""
        job = self._post("api/chartjobs/claim", {"host": socket.gethostname()}) or {}
        icao = job.get("icao")
        if not icao:
            self.state = "idle"
            return False
        exe = amdbgen.find_exe(job.get("exe") or None)
        if exe is None:
            self._post(f"api/chartjobs/{icao}/fail", {"message": f"amdbgen.exe not found on {socket.gethostname()}: "
                                                      "install AMDB Bridge or set its path in the configuration"})
            self.state = "no_exe"
            return False
        work = Path(job["work"]) if job.get("work") else amdbgen.default_work()
        skip, ident = set(job.get("skip") or []), job.get("ident") or icao
        self.state, self.detail = "busy", icao
        last = [0.0]

        def progress(msg: str) -> None:
            self.detail = msg
            if time.time() - last[0] > 3:
                last[0] = time.time()
                with contextlib.suppress(AgentError):
                    self._post(f"api/chartjobs/{icao}/progress", {"message": msg})

        try:
            r = amdbgen.generate(exe, work, icao, ident, skip, progress)
        except Exception as e:      # amdbgen hung, work folder not reachable...
            log.exception("amdbgen %s", icao)
            self._post(f"api/chartjobs/{icao}/fail", {"message": str(e) or e.__class__.__name__})
            return True
        if r["nodata"]:
            self._post(f"api/chartjobs/{icao}/fail", {"message": r["message"], "nodata": True})
            return True
        data = amdbgen.pack(work, icao, ident, skip, layout=not job.get("layout"))   # the server may have it
        q = urllib.parse.urlencode({"made": r["made"], "failed": r["failed"], "message": r["message"]})
        self.agent._request("PUT", f"api/chartjobs/{icao}/result?{q}", data,
                            {"Content-Type": "application/zip", "Content-Length": str(len(data))}, timeout=600)
        log.info("charts %s: %s", icao, r["message"])
        return True

    def run(self) -> None:
        while not self._stop.is_set():
            busy = False
            try:
                busy = self.step()
            except AgentError as e:
                self.state, self.detail = ("off", "") if e.code in (404, 409) else ("error", str(e))
            except Exception as e:
                log.exception("chart worker")
                self.state, self.detail = "error", str(e)
            if not busy:
                self._stop.wait(POLL)
