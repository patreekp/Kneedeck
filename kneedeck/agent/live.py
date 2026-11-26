"""Agent side of the live link (P4b): read the simulator, push the aircraft state to the server about once a second.

States shown in the tray: no SimConnect.dll · waiting for the simulator · sending · Live module off on the server ·
server not reachable. Everything is retried by itself; nothing here stops the file sync of the agent.
"""

from __future__ import annotations

import json
import logging
import socket
import threading
import time
from collections.abc import Callable

from .core import Agent, AgentError
from .simconnect import SimConnect, SimError, find_dll, in_flight

log = logging.getLogger("kneedeck.agent.live")
RETRY_SIM = 5          # s between attempts to connect to the simulator
SILENT = 30            # s without data while connected: reconnect (e.g. the sim crashed without saying goodbye)
OFF_PAUSE = 60         # s to wait when the server's Live module is off
TICK = 0.25


class LiveLink:
    def __init__(self, agent: Agent, dll_path: Callable[[], str | None] = lambda: None, source_factory=None):
        """`source_factory(dll_path) -> object with connect() / poll() / close()`; default: SimConnect."""
        self.agent = agent
        self.dll_path = dll_path
        self.factory = source_factory or SimConnect
        self.state = "starting"
        self.detail = ""
        self.sent = 0
        self.last_sent = 0.0
        self._stop = threading.Event()
        self._src = None
        self.host = socket.gethostname()

    # ---- what the tray shows --------------------------------------------------------------------------
    def text(self) -> str:
        return {"no_dll": "Simulator: SimConnect.dll not found (menu → SimConnect.dll…)",
                "waiting": "Simulator: waiting for MSFS",
                "menu": "Simulator: connected, no flight loaded",
                "sending": "Simulator: sending the aircraft position",
                "off": "Simulator: the Live module is off on the server",
                "server": "Simulator: " + (self.detail or "server not reachable"),
                "error": "Simulator: " + self.detail}.get(self.state, "Simulator: starting")

    # ---- loop ---------------------------------------------------------------------------------------------
    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        while not self._stop.is_set():
            try:
                pause = self._step()
            except Exception as e:
                log.exception("live link")
                self._close()
                self.state, self.detail = "error", str(e)[:80]
                pause = RETRY_SIM
            self._stop.wait(pause)
        self._close()

    def _close(self) -> None:
        if self._src is not None:
            try:
                self._src.close()
            finally:
                self._src = None

    def _step(self) -> float:
        if self._src is None:
            path = find_dll(self.dll_path())
            if path is None and self.factory is SimConnect:
                self.state = "no_dll"
                return RETRY_SIM * 6
            try:
                src = self.factory(path)
                if not src.connect():
                    self.state = "waiting"
                    return RETRY_SIM
            except SimError as e:
                self.state, self.detail = "error", str(e)[:80]
                return RETRY_SIM * 6
            self._src, self._since = src, time.time()
            log.info("connected to the simulator (%s)", path)
            self.state = "menu"
        try:
            st = self._src.poll()
        except SimError as e:
            log.info("%s", e)
            self._close()
            self.state = "waiting"
            return RETRY_SIM
        now = time.time()
        if st is None:
            if now - self._since > SILENT:
                log.info("no data from the simulator for %d s: reconnecting", SILENT)
                self._close()
                self.state = "waiting"
            return TICK
        self._since = now
        if not in_flight(st):
            self.state = "menu"
            return TICK
        return self._push(st)

    def _push(self, st: dict) -> float:
        try:
            self.agent._request("POST", "api/live", json.dumps(dict(st, src=self.host)).encode(),
                                {"Content-Type": "application/json"}, timeout=5)
        except AgentError as e:
            if getattr(e, "code", None) == 404:
                self.state = "off"
                return OFF_PAUSE
            self.state, self.detail = "server", str(e)[:80]
            return RETRY_SIM
        self.sent += 1
        self.last_sent = time.time()
        self.state = "sending"
        return TICK
