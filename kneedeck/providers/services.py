"""Services for charts, weather and map tiles: combine the active providers, add caching."""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
import threading
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import quote

from ..core.geo import gc_nm
from .charts import sort_key

if TYPE_CHECKING:
    from ..config import Settings
    from .manager import ProviderManager
    from .navdata.service import Navdata

log = logging.getLogger(__name__)


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


# ---------------------------------------------------------------------------------------- charts
_CODE = re.compile(r"[A-Z0-9]{3,4}")


class Charts:
    def __init__(self, providers: ProviderManager):
        from .charts.jobs import ChartJobs
        self.pm = providers
        self._layouts: dict = {}
        self.jobs = ChartJobs(providers.settings.data_dir / "state" / "chartjobs.json")
        self._worker: threading.Thread | None = None

    # ---- missing charts: generated or downloaded by the "fetch" providers, in priority order (P5) -----------
    def aliases(self) -> dict[str, str]:
        lnm = next((p for p in self.pm.active("navdata") if p.id == "lnm"), None)
        return getattr(lnm, "aliases", {}) if lnm else {}

    def provider(self, pid: str):
        return next((p for p in self.pm.active("charts") if p.id == pid), None)

    def request(self, icaos: list[str], auto: bool = False, only_missing: bool = False) -> dict[str, str | None]:
        """Ask the first fetch provider that takes each airport. `auto`: only airports with no chart at all, and only
        providers whose automatic mode is on. `only_missing`: skip airports that have charts. Returns {ICAO: job state or None}."""
        out: dict[str, str | None] = {}
        for code in dict.fromkeys(c.strip().upper() for c in icaos):
            if not _CODE.fullmatch(code) or ((auto or only_missing) and self.list(code)):
                continue
            for p in self.pm.active("charts", "fetch"):
                try:
                    if p.fetch(code, self.jobs, auto=auto):
                        if p.options.get("mode") == "local":
                            self._start_worker()
                        break
                except Exception:
                    log.exception("charts %s: fetch %s failed", p.id, code)
            j = self.jobs.get(code)
            out[code] = j["state"] if j else None
        return out

    def _start_worker(self) -> None:
        if self._worker and self._worker.is_alive():
            return
        self._worker = threading.Thread(target=self._work_local, name="kneedeck-amdbgen", daemon=True)
        self._worker.start()

    def _work_local(self) -> None:
        """Local mode: this server runs amdbgen itself, one airport at a time."""
        from ..agent import amdbgen
        while (p := self.provider("amdbgen")) is not None and p.options.get("mode") == "local":
            icao = self.jobs.claim("amdbgen", host="local")
            if icao is None:
                return
            exe = amdbgen.find_exe(p.options.get("exe"))
            if exe is None:
                self.jobs.update(icao, "error", "amdbgen.exe not found on the server PC (AMDB Bridge not installed?)")
                continue
            try:
                r = amdbgen.generate(exe, p.root, icao, self.aliases().get(icao), p.have(icao) - set(
                    x.name for x in (p.root / "carte" / icao).glob("*.pdf")),
                    progress=lambda m, i=icao: self.jobs.update(i, message=m))
                self.jobs.update(icao, "nodata" if r["nodata"] else "done", r["message"], made=r["made"], failed=r["failed"])
            except Exception as e:
                log.exception("amdbgen %s", icao)
                self.jobs.update(icao, "error", str(e) or e.__class__.__name__)


    def list(self, icao: str) -> list[dict]:
        """Charts of every active provider; same kind+label in two providers: the higher priority wins.
        Each entry gets `id` ("<provider>:<ref>") and `url`."""
        out, seen = [], set()
        for p in self.pm.active("charts"):
            try:
                items = p.list(icao)
            except Exception:
                log.exception("charts %s: list failed", p.id)
                continue
            for c in items:
                key = (c["kind"], c["label"].lower())
                if key in seen:
                    continue
                seen.add(key)
                cid = f"{p.id}:{c['ref']}"
                out.append(dict(c, id=cid, source=p.id, url="/charts/file/" + quote(cid)))
        return sorted(out, key=sort_key)

    def file(self, chart_id: str) -> Path | None:
        pid, _, ref = chart_id.partition(":")
        prov = next((p for p in self.pm.active("charts") if p.id == pid), None)
        return prov.file(ref) if prov and ref else None

    def layout(self, icao: str) -> dict | None:
        """Airport layout from amdbgen's AMDB data next to a chart folder (P4c), cached by folder mtime."""
        from .charts import amdb
        folders = [f for p in self.pm.active("charts") for f in getattr(p, "folders", [])]
        d = amdb.find(folders, icao)
        if d is None:
            return None
        key = (str(d), (d / "manifest.json").stat().st_mtime)
        if key not in self._layouts:
            if len(self._layouts) > 20:
                self._layouts.clear()
            self._layouts[key] = amdb.layout(d)
        return self._layouts[key]


# --------------------------------------------------------------------------------------- weather
_ICAO = re.compile(r"[A-Z0-9]{3,4}")
WX_NEAR_NM = 80
WX_MAX_IDS = 12


class Weather:
    """Saved copy in <data>/state/wx.json: {ICAO: {metar, from, dist, fetched}}.
    Reading never goes online; refresh() does (the user's Refresh button)."""

    def __init__(self, settings: Settings, providers: ProviderManager, navdata: Navdata):
        self.settings, self.pm, self.nav = settings, providers, navdata
        self._lock = threading.Lock()

    @property
    def path(self) -> Path:
        return self.settings.data_dir / "state" / "wx.json"

    def _load(self) -> dict:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def get(self, ids: list[str]) -> dict:
        cache = self._load()
        return {i: cache[i] for i in self._clean(ids) if i in cache}

    @staticmethod
    def _clean(ids: list[str]) -> list[str]:
        return [i for i in dict.fromkeys(x.strip().upper() for x in ids) if _ICAO.fullmatch(i)][:WX_MAX_IDS]

    def refresh(self, ids: list[str]) -> dict:
        ids = self._clean(ids)
        provs = self.pm.active("weather")
        if not provs:
            raise RuntimeError("no weather source is switched on")
        now = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
        got: dict[str, dict] = {}
        for p in provs:                       # first provider that reports a station wins
            missing = [i for i in ids if i not in got]
            if missing:
                for k, v in (p.metars(missing) or {}).items():
                    got.setdefault(k, v)
        result = {}
        for icao in ids:
            if icao in got:
                result[icao] = {"metar": got[icao], "from": icao, "dist": 0, "fetched": now}
                continue
            a = self.nav.airport(icao)        # no METAR: closest station within WX_NEAR_NM
            best, dist = None, None
            if a and a.get("lat") is not None:
                for p in provs:
                    near = p.near(a["lat"], a["lon"], WX_NEAR_NM) or []
                    if near:
                        best = min(near, key=lambda d: gc_nm((a["lat"], a["lon"]), (d["lat"], d["lon"])))
                        dist = gc_nm((a["lat"], a["lon"]), (best["lat"], best["lon"]))
                        break
            result[icao] = ({"metar": best, "from": best["icaoId"], "dist": dist, "fetched": now}
                            if best and dist is not None and dist <= WX_NEAR_NM else {"metar": None, "fetched": now})
        with self._lock:
            cache = self._load()
            cache.update(result)
            _write_atomic(self.path, json.dumps(cache, ensure_ascii=False).encode("utf-8"))
        return result


# ----------------------------------------------------------------------------------------- tiles
class Tiles:
    def __init__(self, settings: Settings, providers: ProviderManager):
        self.settings, self.pm = settings, providers

    def styles(self) -> list[dict]:
        out = []
        for p in self.pm.active("tiles"):
            out += [dict(s, source=p.id) for s in p.styles()]
        return out

    def tile(self, style: str, z: int, x: int, y: int) -> bytes | None:
        if not re.fullmatch(r"[a-z0-9\-]{1,32}", style) or not (0 <= z <= 19) or not (0 <= x < 2 ** z) or not (0 <= y < 2 ** z):
            return None
        f = self.settings.data_dir / "cache" / "tiles" / style / str(z) / str(x) / f"{y}.png"
        if f.is_file():
            return f.read_bytes()
        for p in self.pm.active("tiles"):
            if not any(s["id"] == style for s in p.styles()):
                continue
            data = p.fetch(style, z, x, y)
            if data:
                _write_atomic(f, data)
                return data
        return None


# --------------------------------------------------------------------------------------- terrain
class Terrain:
    """Ground elevation along a route, from the terrain providers in priority order (each fills the points the
    previous ones could not answer). Results are kept in <data>/cache/terrain, one file per route, so a route
    sampled online works offline afterwards."""

    def __init__(self, settings: Settings, providers: ProviderManager):
        self.settings, self.pm = settings, providers

    def _cache(self, pts: list[tuple[float, float]]) -> Path:
        import hashlib
        h = hashlib.sha1(json.dumps([(round(a, 5), round(b, 5)) for a, b in pts]).encode()).hexdigest()[:16]
        return self.settings.data_dir / "cache" / "terrain" / f"{h}.json"

    def elevations(self, pts: list[tuple[float, float]]) -> list[float | None]:
        provs = self.pm.active("terrain")
        f = self._cache(pts)
        try:
            cached = json.loads(f.read_text(encoding="utf-8"))
            if len(cached) == len(pts) and all(v is not None for v in cached):
                return cached
        except (OSError, ValueError):
            cached = None
        out: list[float | None] = list(cached) if cached and len(cached) == len(pts) else [None] * len(pts)
        for p in provs:
            miss = [i for i, v in enumerate(out) if v is None]
            if not miss:
                break
            try:
                got = p.elevations([pts[i] for i in miss]) or []
            except Exception:
                log.exception("terrain %s failed", p.id)
                continue
            for i, v in zip(miss, got, strict=False):
                out[i] = v
        if any(v is not None for v in out) and out != cached:
            _write_atomic(f, json.dumps(out).encode("utf-8"))
        return out
