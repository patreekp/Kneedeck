"""Live link API (P4a): sources push the aircraft state, clients follow it as Server-Sent Events."""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from .modules.live import replay as rp
from .modules.live.hub import LiveError
from .modules.tour.tours import logbook_reader
from .security import require_pin

router = APIRouter(prefix="/api/live")
KEEPALIVE_S = 15


def _hub(request: Request):
    if not request.app.state.modules.enabled("live"):
        raise HTTPException(404, "the Live module is switched off")
    return request.app.state.live


@router.get("")
def get_state(request: Request) -> dict:
    hub = _hub(request)
    return {"state": hub.state(), "replay": request.app.state.replay.status}


@router.post("", dependencies=[Depends(require_pin)])
def push(body: dict, request: Request) -> dict:
    """One state from a source (the agent with SimConnect). `src` names it; default: the sender's address."""
    hub = _hub(request)
    src = str(body.get("src") or (request.client.host if request.client else "?"))
    try:
        st = hub.publish(body, src)
    except LiveError as e:
        raise HTTPException(422, str(e)) from e
    return {"ok": True, "t": st["t"]}


@router.get("/stream")
async def stream(request: Request, limit: int = 0) -> StreamingResponse:
    """SSE: one `data:` line with the state (or null) at every change, and at least every KEEPALIVE_S seconds.
    `limit` > 0 ends the stream after that many events (tests)."""
    hub = _hub(request)

    async def events():
        version, sent = hub.version, 0
        yield "retry: 3000\n\n"
        while True:
            yield f"data: {json.dumps(hub.state(), separators=(',', ':'))}\n\n"
            sent += 1
            if limit and sent >= limit:
                return
            version = await asyncio.to_thread(hub.wait, version, KEEPALIVE_S)
            if await request.is_disconnected():
                return

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _logbook(request: Request):
    lb = logbook_reader(request.app.state.tours).logbook_path()
    if lb is None:
        raise HTTPException(409, "no Little Navmap logbook found")
    return lb


@router.get("/flights")
def replay_flights(request: Request) -> list[dict]:
    _hub(request)
    return rp.flights(_logbook(request))


class ReplayStart(BaseModel):
    flight: int | None = None      # default: the newest flight with a track
    speed: float = 10


@router.post("/replay", dependencies=[Depends(require_pin)])
def replay_start(body: ReplayStart, request: Request) -> dict:
    _hub(request)
    lb = _logbook(request)
    fid = body.flight
    if fid is None:
        fl = rp.flights(lb, 1)
        if not fl:
            raise HTTPException(409, "no flight with a recorded track in the logbook")
        fid = fl[0]["id"]
    try:
        return request.app.state.replay.start(lb, fid, body.speed)
    except KeyError as e:
        raise HTTPException(404, "flight not found") from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@router.delete("/replay", dependencies=[Depends(require_pin)])
def replay_stop(request: Request) -> dict:
    _hub(request)
    request.app.state.replay.stop()
    request.app.state.live.clear()
    return request.app.state.replay.status
