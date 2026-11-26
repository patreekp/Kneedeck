"""Checklist files: the open format, its validation and safe writes (DESIGN.md §8, P7a).

Format (one JSON file per aircraft, `<data>/content/checklists/<id>.json`)::

    {"aircraft": "TBM 850", "note": "...", "source": "tbm.pdf",
     "chapters": [{"title": "Normal procedures", "info": false,
                   "sections": [{"title": "Before start", "items": [ITEM, ...]}]}]}

ITEM kinds ("k"):
    item  challenge "t" / response "v", ticked on the tablet; "ind" 0/1 indented, "imp" true = important
    info  like item, but not ticked (limits, legends)
    sub   subtitle inside a section          note  italic note
    warn  warning (shown in red)             text  plain line
    row   table row: "cells": [str, ...]
A chapter with "info": true holds reference pages (nothing to tick).
"""

from __future__ import annotations

import json
import os
import re
import time
import unicodedata
from pathlib import Path

ID_RE = re.compile(r"[A-Za-z0-9_\-]{1,64}")
KINDS = ("item", "info", "sub", "note", "warn", "text", "row")
MAX_TEXT = 500
MAX_ITEMS = 5000


class ChecklistError(ValueError):
    pass


def _s(v, what: str, required: bool = False) -> str:
    if v is None:
        v = ""
    if not isinstance(v, (str, int, float)) or isinstance(v, bool):
        raise ChecklistError(f"{what}: text expected")
    v = str(v).strip()
    if required and not v:
        raise ChecklistError(f"{what}: empty")
    if len(v) > MAX_TEXT:
        raise ChecklistError(f"{what}: too long")
    return v


def _item(it, where: str) -> dict:
    if not isinstance(it, dict):
        raise ChecklistError(f"{where}: object expected")
    k = it.get("k", "item")
    if k not in KINDS:
        raise ChecklistError(f"{where}: unknown kind {k!r}")
    if k == "row":
        cells = it.get("cells")
        if not isinstance(cells, list) or not cells:
            raise ChecklistError(f"{where}: cells expected")
        return {"k": k, "cells": [_s(c, where) for c in cells]}
    out = {"k": k, "t": _s(it.get("t"), where, required=True)}
    if k in ("item", "info"):
        out["v"] = _s(it.get("v"), where)
        out["ind"] = 1 if it.get("ind") else 0
        out["imp"] = bool(it.get("imp"))
    return out


def normalize(doc) -> dict:
    """Check a checklist and return it in canonical form (unknown keys dropped). Raises ChecklistError."""
    if not isinstance(doc, dict):
        raise ChecklistError("object expected")
    out = {"aircraft": _s(doc.get("aircraft"), "aircraft", required=True)}
    for k in ("note", "source"):
        v = _s(doc.get(k), k)
        if v:
            out[k] = v
    if "source" in out and (Path(out["source"]).name != out["source"] or not out["source"].lower().endswith(".pdf")):
        raise ChecklistError("source: a PDF file name expected")
    chapters = doc.get("chapters")
    if not isinstance(chapters, list):
        raise ChecklistError("chapters: list expected")
    n = 0
    out["chapters"] = []
    for ci, c in enumerate(chapters, 1):
        if not isinstance(c, dict) or not isinstance(c.get("sections"), list):
            raise ChecklistError(f"chapter {ci}: sections expected")
        ch = {"title": _s(c.get("title"), f"chapter {ci}", required=True)}
        if c.get("info"):
            ch["info"] = True
        ch["sections"] = []
        for si, s in enumerate(c["sections"], 1):
            where = f"chapter {ci}, section {si}"
            if not isinstance(s, dict) or not isinstance(s.get("items"), list):
                raise ChecklistError(f"{where}: items expected")
            items = [_item(it, f"{where}, line {ii}") for ii, it in enumerate(s["items"], 1)]
            n += len(items)
            ch["sections"].append({"title": _s(s.get("title"), where, required=True), "items": items})
        out["chapters"].append(ch)
    if n > MAX_ITEMS:
        raise ChecklistError("too many lines")
    return out


def clip(doc: dict) -> dict:
    """Cut texts longer than the limit (an imported PDF can have very long lines)."""
    for c in doc.get("chapters", []):
        c["title"] = str(c.get("title", ""))[:MAX_TEXT]
        for s in c.get("sections", []):
            s["title"] = str(s.get("title", ""))[:MAX_TEXT]
            for it in s.get("items", []):
                for k in ("t", "v"):
                    if isinstance(it.get(k), str):
                        it[k] = it[k][:MAX_TEXT]
                if isinstance(it.get("cells"), list):
                    it["cells"] = [str(x)[:MAX_TEXT] for x in it["cells"]]
    return doc


def slug(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    s = re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower()[:48]
    return s or "checklist"


def free_id(folder: Path, name: str, taken: set[str]) -> str:
    base = slug(name)
    cid, i = base, 2
    while cid in taken or (folder / f"{cid}.json").exists():
        cid, i = f"{base}-{i}", i + 1
    return cid


def write_json(path: Path, doc: dict) -> None:
    """Atomic write; the previous version is kept as `<id>.json.bak`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    if path.exists():
        os.replace(path, path.with_name(path.name + ".bak"))
    os.replace(tmp, path)


def trash(path: Path) -> Path:
    """Deleting moves the file (and nothing else) into `.trash/` with a time stamp."""
    d = path.parent / ".trash"
    d.mkdir(exist_ok=True)
    dst = d / f"{path.stem}-{time.strftime('%Y%m%d-%H%M%S')}{path.suffix}"
    os.replace(path, dst)
    return dst
