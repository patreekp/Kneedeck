"""Chart providers (DESIGN.md §7): user folders now; amdbgen and ChartFox in P5.

Chart entry: {label, kind, rwy, ref}   kind: diagram | approach | sid | star | other
`file(ref)` returns the local PDF path (providers that download, like ChartFox, cache first).
"""

from __future__ import annotations

import re
from pathlib import Path

from ..base import Provider

KINDS = ("diagram", "approach", "sid", "star", "other")


class ChartProvider(Provider):
    kind = "charts"

    def list(self, icao: str) -> list[dict]:
        return []

    def file(self, ref: str) -> Path | None:
        return None


_STRUCT = re.compile(r"-(APP|SID|STAR)-(.+)$", re.I)          # amdbgen / Kneedeck names: DTTA-APP-ILS_Z_RWY_01
_OLD_RW = re.compile(r"-RW(\w+)$")                           # old EFB format, one chart per runway
_RWY = re.compile(r"\bRWY?\s*([0-3]?\d[LRC]?)\b", re.I)
_WORDS = [  # free names of user PDFs, first match wins
    ("diagram", re.compile(r"\b(ADC|AERODROME|AIRPORT|DIAGRAM|DIAGRAMMA|GROUND|PARKING|TAXI|APDC|GMC)\b", re.I)),
    ("sid", re.compile(r"\b(SID|DEP|DEPARTURE)\b", re.I)),
    ("star", re.compile(r"\b(STAR|ARR|ARRIVAL)\b", re.I)),
    ("approach", re.compile(r"\b(APP|IAC|ILS|LOC|VOR|NDB|RNAV|RNP|GPS|LPV|APPROACH)\b", re.I)),
]


def classify(stem: str, icao: str) -> dict:
    """File name (without .pdf) -> {label, kind, rwy}."""
    if stem.upper().endswith("-ADC") or "diagramma" in stem.lower():
        return {"label": "Aerodrome chart", "kind": "diagram", "rwy": ""}
    m = _STRUCT.search(stem)
    if m:
        label = m.group(2).replace("_", " ")
        r = _RWY.search(label)
        return {"label": label, "kind": {"APP": "approach", "SID": "sid", "STAR": "star"}[m.group(1).upper()],
                "rwy": r.group(1).upper() if r else ""}
    m = _OLD_RW.search(stem)
    if m:
        return {"label": f"Approach RWY {m.group(1)}", "kind": "approach", "rwy": m.group(1)}
    label = re.sub(rf"^{re.escape(icao)}[\s_\-]*", "", stem, flags=re.I).replace("_", " ").strip() or stem
    words = label.replace("-", " ")
    kind = next((k for k, rx in _WORDS if rx.search(words)), "other")
    r = _RWY.search(words)
    return {"label": label, "kind": kind, "rwy": r.group(1).upper() if r else ""}


def sort_key(c: dict) -> tuple:
    return KINDS.index(c["kind"]) if c["kind"] in KINDS else 9, c["rwy"], c["label"]
