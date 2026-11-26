"""Runs amdbgen (AMDB Bridge) for one airport (P5a): aerodrome chart, every approach chart, and the AMDB layout data.

Used by the agent on the simulator PC and by a server in "local" mode (Kneedeck on the PC where MSFS is installed).
Same steps and file names as the old `genera_carte.py`:
  <work>/carte/<ICAO>/<ICAO>-ADC.pdf, <ICAO>-APP-<procedure>.pdf   <work>/build/<ICAO>/   <work>/cache/
PDFs already there (or listed in `skip`) are not made again.
"""

from __future__ import annotations

import io
import os
import re
import subprocess
import zipfile
from collections.abc import Callable
from pathlib import Path

DEFAULT_EXE = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "AMDB Bridge" / "amdbgen.exe"
LAYOUT_SUFFIXES = (".geojson", ".json")       # the PBF tiles are not needed by Kneedeck


class AmdbgenError(Exception):
    pass


def find_exe(configured: str | None = None) -> Path | None:
    for c in (configured, os.environ.get("KNEEDECK_AMDBGEN"), os.environ.get("AMDBGEN"), str(DEFAULT_EXE)):
        if c and Path(c).is_file():
            return Path(c)
    return None


def default_work() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Kneedeck" / "amdbgen"


def slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_")


def _last(out: str, code) -> str:
    lines = out.strip().splitlines()
    return lines[-1] if lines else f"exit code {code}"


def generate(exe: Path, work: Path, icao: str, ident: str | None = None, skip: set[str] | frozenset = frozenset(),
             progress: Callable[[str], None] = lambda m: None, runner=None) -> dict:
    """Make the charts of `icao` (`ident` = the airport's code in the sim, e.g. FLKK for FLLS).
    Returns {made, failed, nodata, message}. `runner(args, timeout) -> (code, output)` replaces the real process in tests."""
    icao, ms = icao.upper(), (ident or icao).upper()
    out_dir, build, cache = work / "carte" / icao, work / "build", work / "cache"
    for d in (out_dir, build, cache):
        d.mkdir(parents=True, exist_ok=True)

    def run(args: list[str], timeout: int) -> tuple[int, str]:
        if runner is not None:
            return runner(args, timeout)
        r = subprocess.run([str(exe), *args], cwd=work, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.returncode, (r.stdout or "") + (r.stderr or "")

    made = failed = 0
    errors: list[str] = []
    diag = out_dir / f"{icao}-ADC.pdf"
    if (diag.name not in skip and not diag.is_file()) or not (build / ms / "manifest.json").is_file():
        progress(f"{icao}: aerodrome chart (the first time in a new area this can take 15 minutes)")
        code, out = run(["build", ms, "--out", str(build), "--cache", str(cache)], 3600)
        if code == 0 and diag.name not in skip and not diag.is_file():
            code, out = run(["chart", ms, "--dir", str(build), "--out", str(diag)], 600)
            if code == 0 and diag.is_file():
                made += 1
        if code != 0:
            low = out.lower()
            if "not found" in low or "unknown" in low:
                return {"made": 0, "failed": 0, "nodata": True, "message": f"{ms} is not in the simulator"}
            failed += 1
            errors.append("aerodrome chart: " + _last(out, code))
    progress(f"{icao}: approaches")
    code, out = run(["approach-chart", ms, "--list"], 3600)
    apps = re.findall(r"--approach\s+(\S+)\s+(.+?)\s{2,}\d+\s+legs", out) if code == 0 else []
    for i, (app_id, name) in enumerate(apps, 1):
        f = out_dir / f"{icao}-APP-{slug(name)}.pdf"
        if f.name in skip or f.is_file():
            continue
        progress(f"{icao}: {name} ({i}/{len(apps)})")
        code, out = run(["approach-chart", ms, "--approach", app_id, "--out", str(f)], 1800)
        if code == 0 and f.is_file():
            made += 1
        else:
            failed += 1
            errors.append(f"{name}: " + _last(out, code))
    msg = f"{made} new charts" + (f", {failed} failed ({'; '.join(errors[:3])})" if failed else "") + \
          ("" if apps else ", no approaches in the simulator")
    return {"made": made, "failed": failed, "nodata": False, "message": msg}


def pack(work: Path, icao: str, ident: str | None = None, skip: set[str] | frozenset = frozenset(),
         layout: bool = True) -> bytes:
    """Zip of what the server lacks: carte/<ICAO>/*.pdf not in `skip` and (`layout`) the layout data build/<ICAO>/."""
    icao, ms = icao.upper(), (ident or icao).upper()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        d = work / "carte" / icao
        for p in sorted(d.glob("*.pdf")) if d.is_dir() else []:
            if p.name not in skip:
                z.write(p, f"carte/{p.name}")
        b = work / "build" / ms
        for p in sorted(b.iterdir()) if layout and (b / "manifest.json").is_file() else []:
            if p.is_file() and p.suffix.lower() in LAYOUT_SUFFIXES:
                z.write(p, f"build/{p.name}")
    return buf.getvalue()


def unpack(data: bytes, root: Path, icao: str, max_bytes: int = 300 * 1024 * 1024) -> dict:
    """Server side: put an agent's zip into <root>/carte/<ICAO>/ and <root>/build/<ICAO>/ (only plain file names)."""
    icao = icao.upper()
    if not re.fullmatch(r"[A-Z0-9]{3,4}", icao):
        raise AmdbgenError("bad airport code")
    pdfs = layout = 0
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if sum(i.file_size for i in z.infolist()) > max_bytes:
            raise AmdbgenError("result too large")
        for info in z.infolist():
            folder, _, name = info.filename.partition("/")
            if info.is_dir() or not name or "/" in name or "\\" in name or name.startswith("."):
                continue
            if folder == "carte" and name.lower().endswith(".pdf"):
                dest = root / "carte" / icao / name
                pdfs += 1
            elif folder == "build" and name.lower().endswith(LAYOUT_SUFFIXES):
                dest = root / "build" / icao / name
                layout += 1
            else:
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_name(dest.name + ".tmp")
            tmp.write_bytes(z.read(info))
            tmp.replace(dest)
    return {"pdfs": pdfs, "layout": layout}
