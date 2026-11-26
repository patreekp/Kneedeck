"""Checklists (content) and per-flight kneeboard / whiteboard (state)."""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .modules.checklists import store
from .security import require_pin

router = APIRouter(prefix="/api")

EXAMPLES = Path(__file__).resolve().parent / "examples" / "checklists"
_ID = re.compile(r"[A-Za-z0-9_\-]{1,64}")
MAX_STATE_BYTES = 2_000_000


def _need(request: Request, module: str) -> None:
    if not request.app.state.modules.enabled(module):
        raise HTTPException(404, f"module {module} is switched off")


# ------------------------------------------------------------------------------------- checklists
def _user_dir(request: Request) -> Path:
    return request.app.state.settings.data_dir / "content" / "checklists"


def _checklist_dirs(request: Request) -> list[Path]:
    """User checklists first (they win on equal id), then the examples shipped with Kneedeck."""
    return [_user_dir(request), EXAMPLES]


def _checklist_files(request: Request) -> dict[str, Path]:
    out: dict[str, Path] = {}
    for d in _checklist_dirs(request):
        if d.is_dir():
            for p in sorted(d.glob("*.json")):
                if _ID.fullmatch(p.stem):
                    out.setdefault(p.stem, p)
    return out


@router.get("/checklists")
def checklists(request: Request) -> list[dict]:
    _need(request, "checklists")
    out = []
    for cid, p in _checklist_files(request).items():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        src = d.get("source")
        out.append({"id": cid, "aircraft": d.get("aircraft") or cid, "example": p.parent == EXAMPLES,
                    "source": bool(src and (p.parent / src).is_file()), "source_name": src or "",
                    "mtime": int(p.stat().st_mtime)})
    return out


@router.get("/checklist/{cid}")
def checklist(cid: str, request: Request) -> dict:
    _need(request, "checklists")
    p = _checklist_files(request).get(cid)
    if p is None:
        raise HTTPException(404, "checklist not found")
    return json.loads(p.read_text(encoding="utf-8"))


@router.get("/checklist/{cid}/source")
def checklist_source(cid: str, request: Request) -> FileResponse:
    """The PDF the checklist was made from, if it sits next to the JSON."""
    _need(request, "checklists")
    p = _checklist_files(request).get(cid)
    src = json.loads(p.read_text(encoding="utf-8")).get("source") if p else None
    f = (p.parent / src).resolve() if src else None
    if not f or f.parent != p.parent.resolve() or not f.is_file():
        raise HTTPException(404, "no source document")
    return FileResponse(f, media_type="application/pdf", content_disposition_type="inline")


# ------------------------------------------------------------------------- checklist editor (P7a)
MAX_PDF_BYTES = 80_000_000


def _own(request: Request, cid: str) -> Path:
    """The user's file of checklist `cid` (examples cannot be changed: duplicate them)."""
    _need(request, "checklists")
    if not store.ID_RE.fullmatch(cid):
        raise HTTPException(422, "bad id")
    p = _user_dir(request) / f"{cid}.json"
    if not p.is_file():
        raise HTTPException(409 if (EXAMPLES / f"{cid}.json").is_file() else 404,
                            "examples cannot be changed: duplicate them" if (EXAMPLES / f"{cid}.json").is_file()
                            else "checklist not found")
    return p


def _load(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise HTTPException(500, f"unreadable checklist: {e}") from e


def _source_used(folder: Path, name: str, but: Path) -> bool:
    return any(q != but and (_read(q) or {}).get("source") == name for q in folder.glob("*.json"))


def _drop_source(p: Path, name: str | None) -> None:
    if name and (p.parent / name).is_file() and not _source_used(p.parent, name, p):
        store.trash(p.parent / name)


class NewChecklist(BaseModel):
    aircraft: str
    copy_of: str = ""


@router.post("/checklists", dependencies=[Depends(require_pin)])
def new_checklist(body: NewChecklist, request: Request) -> dict:
    """An empty checklist, or a copy of another one (examples included) with its PDF."""
    _need(request, "checklists")
    folder = _user_dir(request)
    files = _checklist_files(request)
    if body.copy_of:
        src = files.get(body.copy_of)
        if src is None:
            raise HTTPException(404, "checklist not found")
        doc = _load(src)
    else:
        doc = {"chapters": [{"title": "Normal procedures", "sections": [{"title": "Before start", "items": []}]}]}
    doc["aircraft"] = body.aircraft
    pdf = doc.get("source")
    try:
        doc = store.normalize({**doc, "source": None})
    except store.ChecklistError as e:
        raise HTTPException(422, str(e)) from e
    cid = store.free_id(folder, body.aircraft, set(files))
    if body.copy_of and pdf and (src.parent / pdf).is_file():
        folder.mkdir(parents=True, exist_ok=True)
        if not (folder / pdf).exists():
            shutil.copyfile(src.parent / pdf, folder / pdf)
        doc["source"] = pdf
    store.write_json(folder / f"{cid}.json", doc)
    return {"id": cid}


async def _receive_pdf(request: Request, tmp: Path) -> None:
    """Stream the raw body into `tmp`; it must be a PDF of acceptable size."""
    tmp.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    with tmp.open("wb") as f:
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_PDF_BYTES:
                break
            f.write(chunk)
    with tmp.open("rb") as f:
        head = f.read(5)
    if size > MAX_PDF_BYTES:
        tmp.unlink()
        raise HTTPException(413, "too large")
    if head != b"%PDF-":
        tmp.unlink()
        raise HTTPException(422, "not a PDF")


def _pdf_name(name: str) -> str:
    fname = Path(name).name.strip()
    if not fname.lower().endswith(".pdf") or len(fname) > 120 or fname.startswith("."):
        raise HTTPException(422, "a .pdf file is expected")
    return fname


@router.post("/checklists/import", dependencies=[Depends(require_pin)])
async def import_checklist(request: Request, aircraft: str, filename: str, first_page: int = 1) -> dict:
    """PDF (raw body) → a new checklist made from it, with the PDF attached: a draft to correct in the editor."""
    from starlette.concurrency import run_in_threadpool

    from .modules.checklists import pdf_import

    _need(request, "checklists")
    fname = _pdf_name(filename)
    if not aircraft.strip():
        raise HTTPException(422, "aircraft name expected")
    folder = _user_dir(request)
    tmp = folder / f".import-{os.getpid()}-{id(request)}.upload"
    await _receive_pdf(request, tmp)
    try:
        doc = await run_in_threadpool(pdf_import.import_pdf, tmp, aircraft.strip(), max(1, first_page))
        doc = store.normalize(store.clip(doc))
    except (pdf_import.ImportFailed, store.ChecklistError) as e:
        tmp.unlink()
        raise HTTPException(422, str(e)) from e
    cid = store.free_id(folder, aircraft, set(_checklist_files(request)))
    stem, n = fname[:-4], 2
    while (folder / fname).exists():                    # never overwrite another checklist's PDF
        fname, n = f"{stem} ({n}).pdf", n + 1
    os.replace(tmp, folder / fname)
    doc["source"] = fname
    store.write_json(folder / f"{cid}.json", doc)
    return {"id": cid, "source": fname, **pdf_import.stats(doc)}


@router.put("/checklist/{cid}", dependencies=[Depends(require_pin)])
async def save_checklist(cid: str, request: Request) -> dict:
    p = _own(request, cid)
    body = await request.body()
    if len(body) > MAX_STATE_BYTES:
        raise HTTPException(413, "too large")
    try:
        doc = json.loads(body)
        doc = store.normalize({**doc, "source": None} if isinstance(doc, dict) else doc)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    src = _load(p).get("source")          # the PDF is changed only through /source
    if src:
        doc["source"] = src
    store.write_json(p, doc)
    return {"ok": True, "id": cid}


@router.delete("/checklist/{cid}", dependencies=[Depends(require_pin)])
def delete_checklist(cid: str, request: Request) -> dict:
    p = _own(request, cid)
    src = _load(p).get("source")
    store.trash(p)
    _drop_source(p, src)
    return {"ok": True}


@router.put("/checklist/{cid}/source", dependencies=[Depends(require_pin)])
async def put_checklist_source(cid: str, name: str, request: Request) -> dict:
    """Attach the PDF the checklist comes from (raw body)."""
    p = _own(request, cid)
    fname = _pdf_name(name)
    tmp = p.parent / f".{cid}.upload"
    await _receive_pdf(request, tmp)
    doc = _load(p)
    old = doc.get("source")
    dst = p.parent / fname
    if dst.exists() and fname != old and _source_used(p.parent, fname, p):
        tmp.unlink()
        raise HTTPException(409, "another checklist uses a PDF with this name")
    if old and old != fname:
        _drop_source(p, old)
    os.replace(tmp, dst)
    doc["source"] = fname
    store.write_json(p, doc)
    return {"ok": True, "source": fname}


@router.delete("/checklist/{cid}/source", dependencies=[Depends(require_pin)])
def delete_checklist_source(cid: str, request: Request) -> dict:
    p = _own(request, cid)
    doc = _load(p)
    old = doc.pop("source", None)
    store.write_json(p, doc)
    _drop_source(p, old)
    return {"ok": True}


# --------------------------------------------------------------------------- kneeboard and board
def _state_file(request: Request, kind: str, key: str) -> Path:
    if not _ID.fullmatch(key):
        raise HTTPException(422, "bad key")
    return request.app.state.settings.data_dir / "state" / kind / f"{key}.json"


def _read(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


async def _write(request: Request, p: Path) -> dict:
    body = await request.body()
    if len(body) > MAX_STATE_BYTES:
        raise HTTPException(413, "too large")
    try:
        json.loads(body)
    except ValueError as e:
        raise HTTPException(422, "not JSON") from e
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_bytes(body)
    os.replace(tmp, p)        # last write wins (DESIGN.md §12)
    return {"ok": True}


@router.get("/kneeboard/{key}")
def get_kneeboard(key: str, request: Request):
    _need(request, "kneeboard")
    return _read(_state_file(request, "kneeboard", key))


@router.put("/kneeboard/{key}")
async def put_kneeboard(key: str, request: Request) -> dict:
    _need(request, "kneeboard")
    return await _write(request, _state_file(request, "kneeboard", key))


@router.get("/board/{key}")
def get_board(key: str, request: Request):
    return _read(_state_file(request, "boards", key))


@router.put("/board/{key}")
async def put_board(key: str, request: Request) -> dict:
    return await _write(request, _state_file(request, "boards", key))
