"""Configuration API used by the /config page (DESIGN.md §3.6)."""

from __future__ import annotations

import socket

import io

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from .config import GENERAL_FIELDS
from .modules.base import BY_ID
from .providers.base import KINDS
from .schema import ValidationError
from .security import PIN_KEY, hash_pin, require_pin, verify_pin

router = APIRouter(prefix="/api/config")


def lan_addresses() -> list[str]:
    """Best guess of the addresses a tablet can use to reach this machine."""
    ips = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))   # TEST-NET, nothing is sent
            ips.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in ips and not ip.startswith("127."):
                ips.append(ip)
    except OSError:
        pass
    return ips


def _bad(e: ValidationError) -> HTTPException:
    return HTTPException(status_code=422, detail={"errors": e.errors})


@router.get("")
def get_config(request: Request) -> dict:
    st = request.app.state
    s = st.settings
    return {
        "general": {"fields": [f.to_json() for f in GENERAL_FIELDS], "values": s.general},
        "providers": {k: st.providers.describe(k) for k in KINDS},
        "modules": st.modules.describe(),
        "security": {"pin_set": bool(s.secret(PIN_KEY)), "pin_locked": s.env_locked(PIN_KEY)},
        "server": {"port": s.port, "addresses": lan_addresses(), "data_dir": str(s.data_dir)},
    }


@router.get("/qr.svg")
def qr(text: str) -> Response:
    """QR code (SVG) of a server address, for the tablet's camera."""
    if not text or len(text) > 200:
        raise HTTPException(422, "text too long")
    import segno

    buf = io.BytesIO()
    segno.make(text, error="m").save(buf, kind="svg", scale=6, border=2, dark="#000", light="#fff")
    return Response(buf.getvalue(), media_type="image/svg+xml")


@router.post("/check-pin")
def check_pin(_: None = Depends(require_pin)) -> dict:
    return {"ok": True}


@router.put("/general", dependencies=[Depends(require_pin)])
def put_general(values: dict, request: Request) -> dict:
    try:
        return request.app.state.settings.update_general(values)
    except ValidationError as e:
        raise _bad(e) from e


@router.put("/providers/{kind}", dependencies=[Depends(require_pin)])
def put_providers(kind: str, entries: list[dict], request: Request) -> list[dict]:
    if kind not in KINDS:
        raise HTTPException(404, "unknown kind")
    pm = request.app.state.providers
    try:
        pm.set_entries(kind, entries)
    except ValidationError as e:
        raise _bad(e) from e
    except PermissionError as e:
        raise HTTPException(409, str(e)) from e
    return pm.describe(kind)


@router.post("/providers/{kind}/{pid}/actions/{action}", dependencies=[Depends(require_pin)])
def run_action(kind: str, pid: str, action: str, request: Request) -> dict:
    try:
        return request.app.state.providers.run_action(kind, pid, action)
    except KeyError as e:
        raise HTTPException(404, "unknown action") from e


@router.get("/providers/{kind}")
def get_providers(kind: str, request: Request) -> list[dict]:
    """Used by the page to follow a running action."""
    if kind not in KINDS:
        raise HTTPException(404, "unknown kind")
    return request.app.state.providers.describe(kind)


class ModuleSwitch(BaseModel):
    enabled: bool


@router.put("/modules/{mid}", dependencies=[Depends(require_pin)])
def put_module(mid: str, body: ModuleSwitch, request: Request) -> list[dict]:
    if mid not in BY_ID:
        raise HTTPException(404, "unknown module")
    mm = request.app.state.modules
    try:
        mm.set_enabled(mid, body.enabled)
    except PermissionError as e:
        raise HTTPException(409, str(e)) from e
    if mid == "tour":
        request.app.state.tour_export.kick()
    return mm.describe()


@router.put("/modules/{mid}/options", dependencies=[Depends(require_pin)])
def put_module_options(mid: str, values: dict, request: Request) -> list[dict]:
    if mid not in BY_ID:
        raise HTTPException(404, "unknown module")
    mm = request.app.state.modules
    try:
        mm.set_options(mid, values)
    except ValidationError as e:
        raise _bad(e) from e
    if mid == "tour":
        request.app.state.tour_export.kick()
    return mm.describe()


class PinChange(BaseModel):
    current: str = ""
    new: str = ""      # empty = remove the PIN


@router.put("/pin")
def put_pin(body: PinChange, request: Request) -> dict:
    s = request.app.state.settings
    stored = s.secret(PIN_KEY)
    if stored and not verify_pin(body.current, stored):
        raise HTTPException(401, "pin")
    new = body.new.strip()
    if new and (len(new) < 4 or not new.isdigit()):
        raise HTTPException(422, {"errors": {"new": "cfg.pin.rule"}})
    try:
        s.set_secrets({PIN_KEY: hash_pin(new) if new else None})
    except PermissionError as e:
        raise HTTPException(409, str(e)) from e
    return {"pin_set": bool(new)}
