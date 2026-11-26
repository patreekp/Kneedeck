"""Kneedeck agent: sends the sim PC's Little Navmap data and flight plans to a Kneedeck server.

What it sends (only what changed, compared with what the server already has):
    little_navmap_<sim>.sqlite      the newest simulator database of LNM
    little_navmap_logbook.sqlite    the LNM logbook
    plans/<file>                    .lnmpln / .pln in the plan folders (newest first, up to MAX_PLANS)

Databases are copied with SQLite's backup API: a consistent snapshot even while Little Navmap is open.
Every POLL seconds it says hello to the server (heartbeat), which also carries the "Sync now" request.
"""

from __future__ import annotations

import json
import logging
import os
import re
import socket
import sqlite3
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from .. import __version__
from ..discovery import probe
from ..providers.navdata.lnm import SIM_DBS, lnm_db_dir

log = logging.getLogger("kneedeck.agent")
POLL = 10
MAX_PLANS = 300
PIN_ENV = "KNEEDECK_AGENT_PIN"
_SAFE = re.compile(r"[^A-Za-z0-9 ._()\-,'&+]")


class AgentError(Exception):
    def __init__(self, msg: str, code: int | None = None):
        super().__init__(msg)
        self.code = code          # HTTP status from the server, when there is one


@dataclass
class LocalFile:
    name: str            # name on the server (inbox)
    path: Path
    mtime: int
    size: int
    sqlite: bool


@dataclass
class Status:
    server: str | None = None
    connected: bool = False
    last_sync: int | None = None
    last_report: list[str] = field(default_factory=list)
    error: str | None = None
    busy: bool = False


def _mtime(p: Path) -> int:
    t = p.stat().st_mtime
    wal = p.with_name(p.name + "-wal")
    if wal.is_file():
        t = max(t, wal.stat().st_mtime)
    return int(t)


def plan_folders(extra: list[str] | None = None) -> list[Path]:
    home = Path.home()
    cands = [home / "Documents" / "Little Navmap Files", home / "OneDrive" / "Documents" / "Little Navmap Files"]
    cands += [Path(p) for p in (extra or [])]
    return [p for p in cands if p.is_dir()]


def local_files(extra_plan_folders: list[str] | None = None) -> list[LocalFile]:
    out: list[LocalFile] = []
    d = lnm_db_dir()
    sims = [d / n for n in SIM_DBS if (d / n).is_file()]
    if sims:
        newest = max(sims, key=_mtime)
        out.append(LocalFile(newest.name, newest, _mtime(newest), newest.stat().st_size, True))
    lb = d / "little_navmap_logbook.sqlite"
    if lb.is_file():
        out.append(LocalFile(lb.name, lb, _mtime(lb), lb.stat().st_size, True))
    plans = []
    for root in plan_folders(extra_plan_folders):
        for dirpath, _, files in os.walk(root):
            for f in files:
                if f.lower().endswith((".lnmpln", ".pln")):
                    p = Path(dirpath) / f
                    plans.append(p)
    seen = set()
    for p in sorted(plans, key=lambda p: p.stat().st_mtime, reverse=True)[:MAX_PLANS]:
        name = "plans/" + _SAFE.sub("_", p.name)
        if name in seen:          # same file name in two folders: the newest wins
            continue
        seen.add(name)
        st = p.stat()
        out.append(LocalFile(name, p, int(st.st_mtime), st.st_size, False))
    return out


def snapshot(src: Path, dst: Path) -> None:
    """Consistent copy of a SQLite database that may be in use (LNM open)."""
    s = sqlite3.connect("file:" + src.as_posix() + "?mode=ro", uri=True, timeout=30)
    d = sqlite3.connect(dst)
    try:
        s.backup(d, pages=8192)
    finally:
        d.close()
        s.close()


class Agent:
    def __init__(self, server: str | None = None, pin: str | None = None, extra_plan_folders: list[str] | None = None):
        self.server = self._norm(server) if server else None
        self.pin = pin if pin is not None else os.environ.get(PIN_ENV) or None
        self.extra = extra_plan_folders or []
        self.status = Status(server=self.server)
        self._stop = threading.Event()
        self._kick = threading.Event()

    @staticmethod
    def _norm(url: str) -> str:
        url = url.strip()
        if not url.startswith("http"):
            url = "http://" + url
        return url.rstrip("/") + "/"

    # ---- server discovery -----------------------------------------------------------------------
    @staticmethod
    def find_servers(timeout: float = 1.5) -> list[dict]:
        found = probe(timeout)
        for f in found:
            f["url"] = f"http://{f['address']}:{f['port']}/"
        return found

    def ensure_server(self) -> str:
        if self.server:
            return self.server
        found = self.find_servers()
        if len(found) == 1:
            self.server = found[0]["url"]
            self.status.server = self.server
            log.info("found Kneedeck server %s (%s)", found[0]["name"], self.server)
            return self.server
        raise AgentError("no Kneedeck server found on the network" if not found else
                         "several Kneedeck servers found: choose one (" + ", ".join(f["url"] for f in found) + ")")

    # ---- HTTP ---------------------------------------------------------------------------------------
    def _request(self, method: str, path: str, data=None, headers=None, timeout: float = 30):
        url = self.ensure_server() + path.lstrip("/")
        h = dict(headers or {})
        if self.pin:
            h["X-Kneedeck-Pin"] = self.pin
        req = urllib.request.Request(url, data=data, method=method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read()
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise AgentError("the server asks for a PIN: set it in the agent") from e
            detail = e.read().decode("utf-8", "replace")[:300]
            raise AgentError(f"server error {e.code}: {detail}", e.code) from e
        except (urllib.error.URLError, OSError) as e:
            raise AgentError(f"server not reachable ({self.server}): {getattr(e, 'reason', e)}") from e
        return json.loads(body) if body else None

    def heartbeat(self) -> dict:
        body = json.dumps({"host": socket.gethostname(), "version": __version__, "last_sync": self.status.last_sync,
                           "message": self.status.error or ""}).encode()
        return self._request("POST", "api/sync/agent", body, {"Content-Type": "application/json"}, timeout=10)

    def upload(self, f: LocalFile) -> None:
        tmpdir = None
        path = f.path
        try:
            if f.sqlite:
                tmpdir = tempfile.mkdtemp(prefix="kneedeck-")
                path = Path(tmpdir) / f.path.name
                snapshot(f.path, path)
            size = path.stat().st_size
            q = urllib.parse.urlencode({"name": f.name, "mtime": f.mtime})
            with open(path, "rb") as fh:
                self._request("PUT", f"api/sync/file?{q}", fh,
                              {"Content-Length": str(size), "Content-Type": "application/octet-stream"}, timeout=600)
        finally:
            if tmpdir:
                for p in Path(tmpdir).glob("*"):
                    p.unlink()
                os.rmdir(tmpdir)

    # ---- one round ------------------------------------------------------------------------------
    def sync_once(self) -> list[str]:
        """Heartbeat, then send every local file the server doesn't have in this version."""
        self.status.busy = True
        try:
            have = self.heartbeat().get("have", {})
            report = []
            for f in local_files(self.extra):
                if have.get(f.name, {}).get("mtime") == f.mtime:
                    continue
                t0 = time.time()
                self.upload(f)
                report.append(f"{f.name}: sent ({f.size / 1048576:.1f} MB, {time.time() - t0:.0f} s)")
                log.info(report[-1])
            self.status.connected, self.status.error = True, None
            self.status.last_sync = int(time.time())
            if report:
                self.status.last_report = report
            return report
        except AgentError as e:
            self.status.connected, self.status.error = False, str(e)
            raise
        finally:
            self.status.busy = False

    # ---- loop ---------------------------------------------------------------------------------------
    def sync_now(self) -> None:
        self._kick.set()

    def stop(self) -> None:
        self._stop.set()
        self._kick.set()

    def run(self) -> None:
        """Poll forever (until stop()). Errors are kept in status and retried at the next round."""
        while not self._stop.is_set():
            try:
                self.sync_once()
            except AgentError as e:
                log.warning("%s", e)
            except Exception:
                log.exception("sync failed")
                self.status.error = "unexpected error, see the log"
            self._kick.wait(POLL)
            self._kick.clear()
