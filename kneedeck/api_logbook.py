"""Kneedeck's own logbook API (P4d): flights recorded from the live link."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from .security import require_pin

router = APIRouter(prefix="/api/logbook")


def _rec(request: Request):
    if not request.app.state.modules.enabled("logbook"):
        raise HTTPException(404, "the Logbook module is switched off")
    return request.app.state.recorder


@router.get("")
def flights(request: Request) -> dict:
    rec = _rec(request)
    return {"flights": list(reversed(rec.flights())), "recording": rec.status(),
            "live": request.app.state.modules.enabled("live")}


@router.get("/{fid}")
def flight(fid: int, request: Request) -> dict:
    rec = _rec(request)
    f = next((x for x in rec.flights() if x["id"] == fid), None)
    if f is None:
        raise HTTPException(404, "flight not found")
    return dict(f, track=rec.track_of(fid))


@router.delete("/{fid}", dependencies=[Depends(require_pin)])
def delete(fid: int, request: Request) -> dict:
    if not _rec(request).delete(fid):
        raise HTTPException(404, "flight not found")
    request.app.state.tour_export.kick()
    return {"ok": True}
