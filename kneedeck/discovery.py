"""LAN discovery (DESIGN.md §3.9): the tablet broadcasts "KNEEDECK?" on UDP 47520, every server answers
with a small JSON. The tablet takes the server address from the answer's source IP (no guessing of
interfaces here) and the HTTP port from the JSON.

In Docker this needs host networking (broadcasts don't cross the bridge); otherwise use the address by hand.
"""

from __future__ import annotations

import json
import logging
import socket
import threading

from . import __version__

DISCOVERY_PORT = 47520
QUERY = b"KNEEDECK?"
log = logging.getLogger(__name__)


def answer(http_port: int) -> bytes:
    return json.dumps({"app": "kneedeck", "version": __version__, "port": http_port,
                       "name": socket.gethostname()}).encode()


class DiscoveryResponder(threading.Thread):
    def __init__(self, http_port: int, udp_port: int = DISCOVERY_PORT, host: str = ""):
        super().__init__(name="kneedeck-discovery", daemon=True)
        self.http_port = http_port
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind((host, udp_port))
        self.port = self.sock.getsockname()[1]
        self._stop = threading.Event()

    def run(self) -> None:
        self.sock.settimeout(1.0)
        while not self._stop.is_set():
            try:
                data, addr = self.sock.recvfrom(512)
            except TimeoutError:
                continue
            except OSError:
                break
            if data.strip() == QUERY:
                try:
                    self.sock.sendto(answer(self.http_port), addr)
                except OSError as e:
                    log.debug("discovery reply to %s failed: %s", addr, e)

    def stop(self) -> None:
        self._stop.set()
        self.sock.close()


def start(http_port: int) -> DiscoveryResponder | None:
    """Start the responder; never fatal (e.g. port taken by another Kneedeck)."""
    try:
        r = DiscoveryResponder(http_port)
    except OSError as e:
        log.warning("LAN discovery not available (UDP %s): %s", DISCOVERY_PORT, e)
        return None
    r.start()
    return r


def probe(timeout: float = 1.5, udp_port: int = DISCOVERY_PORT, target: str = "255.255.255.255") -> list[dict]:
    """What the tablet does: broadcast and collect the answers (used by tests and diagnostics)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    s.settimeout(timeout)
    out = []
    try:
        s.sendto(QUERY, (target, udp_port))
        while True:
            try:
                data, addr = s.recvfrom(512)
            except TimeoutError:
                break
            try:
                out.append(dict(json.loads(data), address=addr[0]))
            except ValueError:
                continue
    finally:
        s.close()
    return out
