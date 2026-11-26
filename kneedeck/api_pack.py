"""Content packs (P7d): a checklist and/or an aircraft profile in one `.kneedeck.json` file, to pass to a friend.

    {"kneedeck_pack": 1, "checklist": {...checklist format...}, "profile": {...profile...}}

Left out on export: the source PDF (often someone else's document) and the profile's registration and callsign
(they are yours). Importing never overwrites: new ids are taken, and the profile points to the imported checklist.
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response

from . import api_aircraft, api_content
from .core import aircraft
from .modules.checklists import store
from .schema import ValidationError
from .security import require_pin

router = APIRouter(prefix="/api")
VERSION = 1
MAX_PACK = 2_000_000


def _checklist(request: Request, cid: str) -> dict:
    p = api_content._checklist_files(request).get(cid)
    if p is None:
        raise HTTPException(404, "checklist not found")
    doc = store.normalize(json.loads(p.read_text(encoding="utf-8")))
    doc.pop("source", None)
    return doc


@router.get("/pack")
def export_pack(request: Request, profile: str = "", checklist: str = "") -> Response:
    """?profile=<id> (with its checklist, if any) or ?checklist=<id>."""
    pack: dict = {"kneedeck_pack": VERSION}
    name = checklist
    if profile:
        p = api_aircraft._files(request).get(profile)
        prof = api_aircraft._read(p) if p else None
        if not prof:
            raise HTTPException(404, "profile not found")
        prof.update(reg="", callsign="")
        pack["profile"] = prof
        checklist = checklist or prof.get("checklist", "")
        name = profile
        if checklist and checklist not in api_content._checklist_files(request):
            checklist = ""                      # a profile whose checklist is gone: export the profile alone
    if checklist:
        pack["checklist"] = _checklist(request, checklist)
    if len(pack) == 1:
        raise HTTPException(422, "nothing to export: give a profile or a checklist")
    body = json.dumps(pack, ensure_ascii=False, indent=1).encode("utf-8")
    return Response(body, media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{name}.kneedeck.json"'})


@router.post("/pack", dependencies=[Depends(require_pin)])
async def import_pack(request: Request) -> dict:
    body = await request.body()
    if len(body) > MAX_PACK:
        raise HTTPException(413, "too large")
    try:
        pack = json.loads(body)
    except ValueError as e:
        raise HTTPException(422, "not a Kneedeck package (not JSON)") from e
    if not isinstance(pack, dict) or not isinstance(pack.get("kneedeck_pack"), int):
        raise HTTPException(422, "not a Kneedeck package")
    if pack["kneedeck_pack"] > VERSION:
        raise HTTPException(422, "package made by a newer Kneedeck: update first")
    # validate everything before writing anything
    try:
        cl = store.normalize({**pack["checklist"], "source": None}) if pack.get("checklist") else None
    except (store.ChecklistError, TypeError) as e:
        raise HTTPException(422, f"checklist: {e}") from e
    try:
        prof = aircraft.normalize(pack["profile"]) if pack.get("profile") else None
    except ValidationError as e:
        raise HTTPException(422, {"errors": e.errors}) from e
    if not cl and not prof:
        raise HTTPException(422, "the package is empty")
    out: dict = {}
    if cl:
        folder = api_content._user_dir(request)
        cid = store.free_id(folder, cl["aircraft"], set(api_content._checklist_files(request)))
        store.write_json(folder / f"{cid}.json", cl)
        out["checklist"] = cid
    if prof:
        if cl:
            prof["checklist"] = out["checklist"]
        elif prof["checklist"] and prof["checklist"] not in api_content._checklist_files(request):
            prof["checklist"] = ""
        folder = api_aircraft._user_dir(request)
        pid = store.free_id(folder, prof["name"], set(api_aircraft._files(request)))
        store.write_json(folder / f"{pid}.json", prof)
        out["profile"] = pid
    return out
