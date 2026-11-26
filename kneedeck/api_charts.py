"""Chart jobs API (P5a): the tablet asks for charts, the agent on the simulator PC does the work.

Tablet:  GET /api/chartjobs, POST /api/chartjobs {icaos}
Agent:   POST /api/chartjobs/claim -> {icao, ident, skip, layout, exe, work} or {}; POST .../{icao}/progress {message};
         PUT .../{icao}/result (zip of PDFs + layout data); POST .../{icao}/fail {message, nodata}
"""

from __future__ import annotations

import zipfile

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from .agent.amdbgen import AmdbgenError, unpack
from .security import require_pin

router = APIRouter(prefix="/api/chartjobs")
MAX_RESULT = 300 * 1024 * 1024


def _charts(request: Request):
    return request.app.state.charts


def _amdbgen(request: Request):
    p = _charts(request).provider("amdbgen")
    if p is None:
        raise HTTPException(409, "the amdbgen chart source is switched off")
    return p


@router.get("")
def jobs(request: Request) -> dict:
    return _charts(request).jobs.all()


class FetchBody(BaseModel):
    icaos: list[str]
    only_missing: bool = False      # e.g. the Tour's "next legs" button


@router.post("")
def fetch(body: FetchBody, request: Request) -> dict:
    """The "Generate charts" button: queue these airports with the first chart source that can make them."""
    if not _charts(request).pm.active("charts", "fetch"):
        raise HTTPException(409, "no chart source can make or download charts: switch one on in the configuration")
    return _charts(request).request(body.icaos[:60], only_missing=body.only_missing)


class Claim(BaseModel):
    host: str = ""


@router.post("/claim", dependencies=[Depends(require_pin)])
def claim(body: Claim, request: Request) -> dict:
    ch = _charts(request)
    p = ch.provider("amdbgen")
    if p is None or p.options.get("mode") != "agent":
        return {}
    icao = ch.jobs.claim("amdbgen", host=body.host)
    if icao is None:
        return {}
    return {"icao": icao, "ident": ch.aliases().get(icao, icao), "skip": sorted(p.have(icao)),
            "layout": ch.layout(icao) is not None,
            "exe": p.options.get("exe") or "", "work": p.options.get("work") or ""}


class Note(BaseModel):
    message: str = ""
    nodata: bool = False


@router.post("/{icao}/progress", dependencies=[Depends(require_pin)])
def progress(icao: str, body: Note, request: Request) -> dict:
    if _charts(request).jobs.update(icao, message=body.message[:300]) is None:
        raise HTTPException(404, "no such job")
    return {"ok": True}


@router.post("/{icao}/fail", dependencies=[Depends(require_pin)])
def fail(icao: str, body: Note, request: Request) -> dict:
    if _charts(request).jobs.update(icao, "nodata" if body.nodata else "error", body.message[:300]) is None:
        raise HTTPException(404, "no such job")
    return {"ok": True}


@router.put("/{icao}/result", dependencies=[Depends(require_pin)])
async def result(icao: str, request: Request, made: int = 0, failed: int = 0, message: str = "") -> dict:
    p = _amdbgen(request)
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_RESULT:
            raise HTTPException(413, "result too large")
    try:
        got = unpack(bytes(data), p.root, icao)
    except AmdbgenError as e:
        raise HTTPException(422, str(e)) from e
    except zipfile.BadZipFile as e:
        raise HTTPException(422, f"unreadable result: {e}") from e
    _charts(request).jobs.update(icao, "done", message[:300], made=made, failed=failed, **got)
    return got
