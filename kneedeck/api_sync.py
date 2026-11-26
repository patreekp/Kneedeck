"""Sync API: files from the sim PC (agent or manual upload) into <data>/sync."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from .inbox import MAX_BYTES, InboxError, check_name
from .security import require_pin

router = APIRouter(prefix="/api/sync")


def _inbox(request: Request):
    return request.app.state.inbox


@router.get("")
def status(request: Request) -> dict:
    ib = _inbox(request)
    return {"files": ib.files(), "agent": ib.agent, "requested": ib.requested}


@router.put("/file", dependencies=[Depends(require_pin)])
async def put_file(request: Request, name: str, mtime: float | None = None) -> dict:
    """Body = the raw file, streamed to disk (an LNM database is ~1 GB)."""
    ib = _inbox(request)
    try:
        tmp = ib.tmp_path(name)
    except InboxError as e:
        raise HTTPException(422, str(e)) from e
    size = 0
    try:
        with open(tmp, "wb") as fh:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_BYTES:
                    raise HTTPException(413, "file too large")
                fh.write(chunk)
        expected = request.headers.get("content-length")
        if expected and int(expected) != size:
            raise HTTPException(400, f"incomplete upload ({size} of {expected} bytes)")
        try:
            result = ib.accept(name, tmp, mtime)
        except InboxError as e:
            raise HTTPException(422, str(e)) from e
    finally:
        if tmp.exists():
            tmp.unlink()
    request.app.state.providers.reload()   # e.g. the LNM provider may switch on now that a database exists
    request.app.state.tour_export.kick()   # a new logbook: refresh the tour files (P6b-2)
    return result


@router.delete("/file", dependencies=[Depends(require_pin)])
def delete_file(request: Request, name: str) -> dict:
    try:
        ok = _inbox(request).delete(check_name(name))
    except InboxError as e:
        raise HTTPException(422, str(e)) from e
    if not ok:
        raise HTTPException(404, "not found")
    return {"deleted": name}


@router.post("/request", dependencies=[Depends(require_pin)])
def request_sync(request: Request) -> dict:
    """The "Sync now" button: the agent sees it at its next heartbeat (within 30 s)."""
    _inbox(request).requested = True
    return {"requested": True}


class Heartbeat(BaseModel):
    host: str = ""
    version: str = ""
    last_sync: int | None = None
    message: str = ""


@router.post("/agent", dependencies=[Depends(require_pin)])
def agent_heartbeat(body: Heartbeat, request: Request) -> dict:
    ib = _inbox(request)
    return {"sync_now": ib.heartbeat(body.model_dump()),
            "have": {f["name"]: {"size": f["size"], "mtime": f["mtime"]} for f in ib.files()}}
