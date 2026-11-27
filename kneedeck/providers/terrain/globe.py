"""GLOBE elevation tiles (NOAA, 30 arc-seconds, about 1 km): the files Little Navmap uses for its profile.

16 files a10g … p10g, each a grid of 10800 columns (90° of longitude) of little-endian int16 metres, rows from
north to south: a-d 90°N-50°N (4800 rows), e-h 50°N-0°, i-l 0°-50°S (6000 rows), m-p 50°S-90°S (4800 rows);
in each band the four tiles go west to east from 180°W. -500 means no data (the sea).
"""

from __future__ import annotations

import os
import re
import shutil
import struct
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from ... import __version__
from ...schema import Field
from ..base import OK, WARNING, Health, register
from . import TerrainProvider

M_TO_FT = 3.28084
COLS = 10800
PER_DEG = 120
# (north edge, south edge, rows) of the four latitude bands
BANDS = ((90, 50, 4800), (50, 0, 6000), (0, -50, 6000), (-50, -90, 4800))
NAMES = [f"{c}10g" for c in "abcdefghijklmnop"]
DOWNLOAD_URL = "https://www.ngdc.noaa.gov/mgg/topo/DATATILES/elev/all10g.zip"


def lnm_globe_dir() -> Path | None:
    """The GLOBE folder set in Little Navmap's options, if any."""
    base = os.environ.get("APPDATA")
    ini = (Path(base) if base else Path.home() / ".config") / "ABarthel" / "little_navmap.ini"
    try:
        text = ini.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    m = re.search(r"^Widget_lineEditCacheOfflineDataPath=(.+)$", text, re.M)
    if not m:
        return None
    p = m.group(1).strip().strip('"').replace("\\\\", "\\")
    return Path(p) if p else None


def tile_of(lat: float, lon: float) -> tuple[str, int, int]:
    """(file name, row, column) of the cell holding a point."""
    lat = max(-90.0, min(90.0, lat))
    lon = ((lon + 180.0) % 360.0) - 180.0
    band = next(i for i, (n, s, _) in enumerate(BANDS) if lat >= s or i == 3)
    north, _, rows = BANDS[band]
    col4 = min(3, int((lon + 180.0) // 90))
    row = min(rows - 1, max(0, int((north - lat) * PER_DEG)))
    col = min(COLS - 1, max(0, int((lon + 180.0 - col4 * 90) * PER_DEG)))
    return NAMES[band * 4 + col4], row, col


def _has_tiles(d: Path | None) -> bool:
    return d is not None and d.is_dir() and any((d / n).is_file() for n in NAMES)


@register
class GlobeTiles(TerrainProvider):
    id = "globe"
    name = "GLOBE (NOAA)"
    description = "prov.globe.desc"
    capabilities = frozenset({"offline"})
    fields = (Field("folder", "path", "prov.globe.folder", "", help="prov.globe.folder.help"),)
    actions = (("download", "prov.globe.download"),)

    @classmethod
    def default_on(cls, settings) -> bool:
        return True

    def own_dir(self) -> Path:
        return self.settings.data_dir / "terrain" / "globe"

    @property
    def folder(self) -> Path | None:
        if self.options["folder"]:
            return Path(self.options["folder"])
        for d in (self.own_dir(), lnm_globe_dir()):
            if _has_tiles(d):
                return d
        return None

    def health(self) -> Health:
        d = self.folder
        if not _has_tiles(d):
            return Health(WARNING, "prov.globe.h.none")
        n = sum((d / x).is_file() for x in NAMES)
        return Health(OK if n == 16 else WARNING, "prov.globe.h.ok", {"n": n, "path": str(d)})

    def elevations(self, points):
        d = self.folder
        out: list[float | None] = [None] * len(points)
        if not _has_tiles(d):
            return out
        by_file: dict[str, list[tuple[int, int, int]]] = {}
        for i, (lat, lon) in enumerate(points):
            name, row, col = tile_of(lat, lon)
            by_file.setdefault(name, []).append((i, row, col))
        for name, cells in by_file.items():
            f = d / name
            if not f.is_file():
                continue
            with f.open("rb") as fh:
                for i, row, col in cells:
                    fh.seek((row * COLS + col) * 2)
                    b = fh.read(2)
                    if len(b) == 2:
                        v = struct.unpack("<h", b)[0]
                        out[i] = 0.0 if v == -500 else round(v * M_TO_FT)
        return out

    def run_action(self, name, progress):
        if name != "download":
            raise NotImplementedError(name)
        dest = self.own_dir()
        dest.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(DOWNLOAD_URL, headers={"User-Agent": f"kneedeck/{__version__}"})
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            zpath = Path(tmp) / "globe.zip"
            with urllib.request.urlopen(req, timeout=60) as r, zpath.open("wb") as out:
                total = int(r.headers.get("Content-Length") or 0)
                got = 0
                while chunk := r.read(1 << 20):
                    out.write(chunk)
                    got += len(chunk)
                    progress("prov.globe.dl.progress", mb=got >> 20, total=total >> 20)
            progress("prov.globe.dl.unzip")
            n = 0
            with zipfile.ZipFile(zpath) as z:
                for m in z.infolist():
                    base = m.filename.rsplit("/", 1)[-1].lower()
                    if base in NAMES:
                        with z.open(m) as src, (dest / (base + ".tmp")).open("wb") as dst:
                            shutil.copyfileobj(src, dst, 1 << 20)
                        os.replace(dest / (base + ".tmp"), dest / base)
                        n += 1
        if not n:
            raise RuntimeError("no GLOBE tiles in the downloaded file")
        return "prov.globe.dl.done", {"n": n}
