"""Sync inbox on the server: <data>/sync, filled by the agent or by uploads (DESIGN.md §11.3).

Accepted files (nothing else):
    little_navmap_<sim>.sqlite      simulator databases of Little Navmap   -> navdata provider "lnm"
    little_navmap_logbook.sqlite    LNM logbook                            -> logbook / tour (P4, P6)
    plans/<name>.lnmpln | .pln      flight plans                           -> plan provider "folders"

A file is written to a temporary name, validated (SQLite opens and has the expected tables; plans parse),
then atomically replaces the previous one: the providers never see half a file.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import time
from pathlib import Path

from .core.plan import PlanError, parse_plan

MAX_BYTES = 4 * 1024 ** 3
_DB = re.compile(r"little_navmap_(msfs24|msfs|xp12|xp11|p3dv6|p3dv5|p3dv4|fsx|navigraph|logbook)\.sqlite")
_PLAN = re.compile(r"plans/[A-Za-z0-9 ._()\-,'&+]{1,150}\.(lnmpln|pln)", re.I)
_EXPECTED_TABLE = {"logbook": "logbook"}   # every simulator database has "airport"


class InboxError(ValueError):
    pass


def check_name(name: str) -> str:
    name = name.replace("\\", "/").strip()
    if ".." in name or name.startswith("/") or not (_DB.fullmatch(name) or _PLAN.fullmatch(name)):
        raise InboxError(f"not accepted: {name!r}")
    return name


class Inbox:
    def __init__(self, data_dir: Path):
        self.dir = data_dir / "sync"
        self._lock = threading.Lock()
        self.requested = False                # "Sync now" pressed on the config page
        self.agent: dict | None = None        # last heartbeat of an agent

    # ---- receiving ------------------------------------------------------------------------------
    def tmp_path(self, name: str) -> Path:
        check_name(name)
        p = self.dir / ".incoming" / (name.replace("/", "__") + f".{os.getpid()}.{threading.get_ident()}.part")
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def accept(self, name: str, tmp: Path, mtime: float | None) -> dict:
        """Validate `tmp` and move it in place of `name`. Raises InboxError (and removes tmp) if invalid."""
        name = check_name(name)
        try:
            if name.endswith(".sqlite"):
                self._check_sqlite(tmp, name)
            else:
                try:
                    parse_plan(name, tmp.read_bytes())
                except PlanError as e:
                    raise InboxError(f"{name}: {e}") from e
            dst = self.dir / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            if mtime:
                os.utime(tmp, (mtime, mtime))
            with self._lock:
                for attempt in range(20):   # Windows: a reader may hold the old file open for a moment
                    try:
                        os.replace(tmp, dst)
                        break
                    except PermissionError:
                        if attempt == 19:
                            raise
                        time.sleep(0.25)
                self._note(name)
            return self.describe(name)
        finally:
            if tmp.exists():
                tmp.unlink()

    @staticmethod
    def _check_sqlite(p: Path, name: str) -> None:
        try:
            con = sqlite3.connect("file:" + p.as_posix() + "?mode=ro", uri=True)
            try:
                kind = name[len("little_navmap_"):-len(".sqlite")]
                table = _EXPECTED_TABLE.get(kind, "airport")
                if not con.execute("select 1 from sqlite_master where type='table' and name=?", (table,)).fetchone():
                    raise InboxError(f"{name}: not a Little Navmap database (no '{table}' table)")
                con.execute("pragma schema_version").fetchone()
            finally:
                con.close()
        except sqlite3.DatabaseError as e:
            raise InboxError(f"{name}: not a valid SQLite file ({e})") from e

    def delete(self, name: str) -> bool:
        p = self.dir / check_name(name)
        if p.is_file():
            p.unlink()
            self._forget(name)
            return True
        return False

    # ---- bookkeeping ----------------------------------------------------------------------------
    @property
    def _state_path(self) -> Path:
        return self.dir / ".received.json"

    def _received(self) -> dict:
        try:
            return json.loads(self._state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _note(self, name: str) -> None:
        st = self._received()
        st[name] = int(time.time())
        self._state_path.write_text(json.dumps(st), encoding="utf-8")

    def _forget(self, name: str) -> None:
        st = self._received()
        st.pop(name, None)
        self._state_path.write_text(json.dumps(st), encoding="utf-8")

    def describe(self, name: str) -> dict:
        p = self.dir / name
        stt = p.stat()
        return {"name": name, "size": stt.st_size, "mtime": int(stt.st_mtime), "received": self._received().get(name)}

    def files(self) -> list[dict]:
        if not self.dir.is_dir():
            return []
        out = []
        for p in sorted(self.dir.rglob("*")):
            rel = p.relative_to(self.dir).as_posix()
            if p.is_file() and not rel.startswith(".") and (_DB.fullmatch(rel) or _PLAN.fullmatch(rel)):
                out.append(self.describe(rel))
        return out

    def heartbeat(self, info: dict) -> bool:
        """An agent says hello; returns (and clears) the "sync now" request."""
        self.agent = dict(info, seen=int(time.time()))
        req, self.requested = self.requested, False
        return req
