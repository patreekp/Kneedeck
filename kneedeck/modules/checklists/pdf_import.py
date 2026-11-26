"""PDF → checklist draft (P7b). Generalized from the old EFB's `checklist_pdf2json.py`; uses pdfminer.six (MIT).

The result is a *draft* to correct in the editor. Layout rules (positions are scaled to the page width, so the
compact A5 checklists the old script was written for give the same result):

- running header / footer (top 6 % / bottom 7 % of the page, or a line repeated on most pages) dropped
- white bold text (a heading on a dark band)        -> new section; "(CONT.)" continues the previous one
- bold centred line, larger body                    -> chapter (e.g. NORMAL PROCEDURES)
- bold centred line, body size                      -> subtitle inside the section
- text on the left + value on the right, or "ITEM ..... VALUE" -> item (indented if further right, important if bold)
- italics -> note; a step starting with "-" -> item without value; other several-cell lines -> table row; else text
- documents without white headings: a bold line alone on the left, all in capitals, starts a section
"""

from __future__ import annotations

import re
from collections import Counter

REF_W = 413.86                    # width of the A5 pages the original rules were measured on
LEADER = re.compile(r"\s*(?:\.\s?){3,}\s*|\s*…+\s*|\s*_{3,}\s*")


class ImportFailed(ValueError):
    pass


# ----------------------------------------------------------------------------------------- reading
def _is_white(c) -> bool:
    col = getattr(getattr(c, "graphicstate", None), "ncolor", None)
    if isinstance(col, (int, float)):
        return col >= 0.97
    if isinstance(col, (list, tuple)):
        if len(col) == 3:
            return all(v >= 0.97 for v in col)
        if len(col) == 4:                               # CMYK: white = no ink
            return all(v <= 0.03 for v in col)
        if len(col) == 1:
            return col[0] >= 0.97
    return False


def _font_style(name: str) -> tuple[bool, bool]:
    n = name.split("+", 1)[-1].lower()
    bold = any(k in n for k in ("bold", "black", "heavy", "semibold", "demi"))
    italic = "italic" in n or "oblique" in n
    return bold, italic


def _spans_of_page(page) -> list[dict]:
    """Runs of characters with the same font and colour, split where a wide gap separates them."""
    from pdfminer.layout import LTChar, LTTextLine

    H = page.height
    out: list[dict] = []

    def flush(chars):
        txt = "".join(ch for _, ch in chars).strip()
        real = [c for c, _ in chars if c is not None]
        if not txt or not real:
            return
        c0 = real[0]
        bold, italic = _font_style(c0.fontname)
        top = H - max(c.y1 for c in real)
        out.append({"t": txt, "x0": min(c.x0 for c in real), "x1": max(c.x1 for c in real),
                    "y": top, "yb": H - c0.matrix[5], "size": round(max(c.size for c in real), 1),
                    "bold": bold, "italic": italic, "white": _is_white(c0)})

    def walk(o):
        if isinstance(o, LTTextLine):
            cur, key, last = [], None, None
            for c in o:
                if not isinstance(c, LTChar):
                    cur.append((None, c.get_text()))
                    continue
                k = (c.fontname, _is_white(c))
                gap = c.x0 - last.x1 if last is not None else 0
                if cur and (k != key or gap > 1.2 * c.size):
                    flush(cur)
                    cur = []
                cur.append((c, c.get_text()))
                key, last = k, c
            flush(cur)
            return
        if hasattr(o, "__iter__"):
            for x in o:
                walk(x)

    walk(page)
    return out


def _lines_of(spans):
    spans.sort(key=lambda s: (round(s["yb"]), s["x0"]))
    lines = []
    for s in spans:          # same line = same baseline (symbols such as ▸ have their own height)
        if lines and abs(lines[-1][0]["yb"] - s["yb"]) < 2:
            lines[-1].append(s)
        else:
            lines.append([s])
    for ln in lines:
        ln.sort(key=lambda s: s["x0"])
    return lines


def _skip_to(path, first_page: int):
    """0-based numbers of the pages to read (None = all)."""
    if first_page <= 1:
        return None
    from pdfminer.pdfpage import PDFPage
    with open(path, "rb") as f:
        n = sum(1 for _ in PDFPage.get_pages(f))
    return set(range(first_page - 1, n))


def read_pages(path, first_page: int = 1) -> list[tuple[float, float, list[list[dict]]]]:
    """[(width, height, lines)] of each page from `first_page` (1-based)."""
    try:
        from pdfminer.high_level import extract_pages
        from pdfminer.layout import LAParams
        from pdfminer.pdfparser import PDFSyntaxError
    except ImportError as e:                       # pragma: no cover - dependency missing
        raise ImportFailed("pdfminer.six is not installed") from e
    pages = []
    try:
        # boxes_flow=None: no reading-order analysis of text boxes (slow; lines are regrouped here anyway)
        lap = LAParams(line_margin=0.2, char_margin=1.5, boxes_flow=None)
        for page in extract_pages(str(path), laparams=lap, page_numbers=_skip_to(path, first_page)):
            pages.append((page.width, page.height, _lines_of(_spans_of_page(page))))
    except PDFSyntaxError as e:
        raise ImportFailed(f"not a readable PDF: {e}") from e
    except Exception as e:                         # pdfminer raises many kinds (encryption, broken streams)
        raise ImportFailed(f"the PDF could not be read: {type(e).__name__}: {e}") from e
    if not pages:
        raise ImportFailed("no pages")
    if not any(lines for _, _, lines in pages):
        raise ImportFailed("no text found: is it a scanned PDF? (text recognition is not supported)")
    return pages


# ----------------------------------------------------------------------------------------- parsing
def _drop_running(pages):
    """Remove header/footer lines: inside the top 6 % / bottom 7 %, or repeated (same text) on most pages."""
    def norm(ln):
        return re.sub(r"\d+", "#", " ".join(s["t"] for s in ln))
    rep = Counter()
    for _w, H, lines in pages:
        for k in {norm(ln) for ln in lines if ln[0]["y"] < H * 0.1 or ln[0]["y"] > H * 0.9}:
            rep[k] += 1
    many = {k for k, n in rep.items() if len(pages) >= 3 and n >= 0.6 * len(pages)}
    out = []
    for W, H, lines in pages:
        keep = [ln for ln in lines if H * 0.06 <= ln[0]["y"] <= H * 0.935 and norm(ln) not in many]
        out.append((W, H, keep))
    return out


def parse(pages) -> list[dict]:
    pages = _drop_running(pages)
    has_white = any(s["white"] for _, _, lines in pages for ln in lines for s in ln)
    sizes = Counter(round(s["size"]) for _, _, lines in pages for ln in lines for s in ln)
    body = sizes.most_common(1)[0][0] if sizes else 9
    chapters: list[dict] = []
    chapter = section = None

    def new_chapter(title):
        nonlocal chapter
        chapter = {"title": title, "sections": []}
        chapters.append(chapter)

    def new_section(title):
        nonlocal section
        cont = re.sub(r"\s*\(CONT(\.|INUED)?\)\s*$", "", title, flags=re.I)
        if cont != title and section and section["title"].lower() == cont.lower():
            return
        if chapter is None:
            new_chapter("CHECKLIST")
        section = {"title": cont, "items": []}
        chapter["sections"].append(section)

    for W, _H, lines in pages:
        f = W / REF_W
        for line in lines:
            first = line[0]
            text = " ".join(s["t"] for s in line)
            centered = len(line) == 1 and first["x0"] > 90 * f and first["x1"] < 330 * f
            if first["white"]:
                new_section(text)
                continue
            heading_size = first["size"] >= 9 if has_white else first["size"] >= body * 1.12
            if centered and first["bold"] and not first["italic"] and heading_size:
                new_chapter(text.title() if text.isupper() else text)
                section = None
                continue
            if (not has_white and len(line) == 1 and first["bold"] and not first["italic"] and text.isupper()
                    and len(text) > 2 and not LEADER.search(text)):
                new_section(text)                   # documents without heading bands
                continue
            if section is None:
                new_section(chapter["title"] if chapter else "NOTES")
            if centered and first["bold"] and not first["italic"]:
                section["items"].append({"k": "sub", "t": text})
                continue
            right = [s for s in line if s["x1"] > 380 * f and s["x0"] > 200 * f]
            left = [s for s in line if s not in right]
            is_item = len(line) >= 2 and right and left and left[0]["x0"] < 70 * f and len(left) <= 2
            if not is_item and all(s["italic"] for s in line):
                section["items"].append({"k": "note", "t": text})
                continue
            if is_item:
                section["items"].append({
                    "k": "item", "t": " ".join(s["t"] for s in left), "v": " ".join(s["t"] for s in right),
                    "ind": 1 if left[0]["x0"] > 45 * f else 0, "imp": all(s["bold"] for s in line)})
                continue
            parts = LEADER.split(text, maxsplit=1)
            if len(parts) == 2 and parts[0] and parts[1]:          # "Battery ........ ON"
                section["items"].append({"k": "item", "t": parts[0], "v": parts[1],
                                         "ind": 1 if first["x0"] > 45 * f else 0, "imp": all(s["bold"] for s in line)})
            elif re.match(r"^[-@•]", text):                          # a step of a flow procedure
                section["items"].append({"k": "item", "t": re.sub(r"^[-•]\s*", "", text), "v": "",
                                         "ind": 0, "imp": all(s["bold"] for s in line)})
            elif len(line) >= 2:
                section["items"].append({"k": "row", "cells": [s["t"] for s in line]})
            else:
                section["items"].append({"k": "text", "t": text})
    # clean up: empty sections; pages before the first chapter (legend, notes, limits) = Info, nothing to tick
    for c in chapters:
        c["sections"] = [s for s in c["sections"] if s["items"]]
        if c["title"] == "CHECKLIST":
            c["title"], c["info"] = "Info", True
            for s in c["sections"]:
                for it in s["items"]:
                    if it["k"] == "item":
                        it["k"] = "info"
    return [c for c in chapters if c["sections"]]


def import_pdf(path, aircraft: str, first_page: int = 1) -> dict:
    chapters = parse(read_pages(path, first_page))
    if not chapters:
        raise ImportFailed("nothing recognised in the PDF")
    return {"aircraft": aircraft, "chapters": chapters}


def stats(doc: dict) -> dict:
    n = Counter(it["k"] for c in doc["chapters"] for s in c["sections"] for it in s["items"])
    return {"chapters": len(doc["chapters"]), "sections": sum(len(c["sections"]) for c in doc["chapters"]),
            "lines": sum(n.values()), "items": n.get("item", 0)}
