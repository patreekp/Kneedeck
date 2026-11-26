"""Aircraft profiles API (P7c). Reading is free (the tablets use it); changes need the PIN."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from .core import aircraft
from .modules.checklists import store
from .schema import ValidationError
from .security import require_pin

router = APIRouter(prefix="/api")

EXAMPLES = Path(__file__).resolve().parent / "examples" / "aircraft"


def _user_dir(request: Request) -> Path:
    return request.app.state.settings.data_dir / "content" / "aircraft"


def _files(request: Request) -> dict[str, Path]:
    """User profiles first (they win on equal id), then the examples."""
    out: dict[str, Path] = {}
    for d in (_user_dir(request), EXAMPLES):
        if d.is_dir():
            for p in sorted(d.glob("*.json")):
                if store.ID_RE.fullmatch(p.stem):
                    out.setdefault(p.stem, p)
    return out


def _read(p: Path) -> dict | None:
    try:
        return aircraft.normalize(json.loads(p.read_text(encoding="utf-8")))
    except (OSError, ValueError, ValidationError):
        return None


@router.get("/aircraft")
def list_aircraft(request: Request) -> dict:
    profiles = []
    for pid, p in _files(request).items():
        d = _read(p)
        if d:
            profiles.append({"id": pid, "example": p.parent == EXAMPLES, **d})
    return {"fields": [f.to_json() for f in aircraft.FIELDS], "profiles": profiles}


def _own(request: Request, pid: str) -> Path:
    if not store.ID_RE.fullmatch(pid):
        raise HTTPException(422, "bad id")
    p = _user_dir(request) / f"{pid}.json"
    if not p.is_file():
        if (EXAMPLES / f"{pid}.json").is_file():
            raise HTTPException(409, "examples cannot be changed: duplicate them")
        raise HTTPException(404, "profile not found")
    return p


class NewProfile(BaseModel):
    name: str
    copy_of: str = ""


@router.post("/aircraft", dependencies=[Depends(require_pin)])
def new_profile(body: NewProfile, request: Request) -> dict:
    files = _files(request)
    base = {}
    if body.copy_of:
        if body.copy_of not in files:
            raise HTTPException(404, "profile not found")
        base = _read(files[body.copy_of]) or {}
    try:
        doc = aircraft.normalize({**base, "name": body.name})
    except ValidationError as e:
        raise HTTPException(422, {"errors": e.errors}) from e
    folder = _user_dir(request)
    pid = store.free_id(folder, body.name, set(files))
    store.write_json(folder / f"{pid}.json", doc)
    return {"id": pid}


@router.put("/aircraft/{pid}", dependencies=[Depends(require_pin)])
def save_profile(pid: str, values: dict, request: Request) -> dict:
    p = _own(request, pid)
    try:
        doc = aircraft.normalize(values)
    except ValidationError as e:
        raise HTTPException(422, {"errors": e.errors}) from e
    store.write_json(p, doc)
    return {"id": pid, **doc}


@router.delete("/aircraft/{pid}", dependencies=[Depends(require_pin)])
def delete_profile(pid: str, request: Request) -> dict:
    store.trash(_own(request, pid))
    return {"ok": True}
