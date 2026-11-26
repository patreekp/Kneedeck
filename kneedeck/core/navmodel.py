"""Normalisation shared by navdata providers: frequency types, runway surfaces, countries.

Airport dict returned by every navdata provider (the client relies on these keys):

    icao, ident, name, city, country, elev (ft), ta (ft | None), fuel [str], lat, lon,
    magvar (deg, east positive | None),
    coms: [{type, list: [{f: "118.100", name}]}]          ordered by COM_ORDER
    rwys: [{ends: [a, b], len (ft), width (ft), surf, hard, hdg: [mag "009" | None],
            thdg: [true deg], ils: [{rwy, id, f, crs}]}]  longest first
    apps: [{name, rwy}]
    source: provider id
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

# ---- frequencies ------------------------------------------------------------------------------
COM_ORDER = ["ATIS", "AWOS", "ASOS", "CLR", "GND", "TWR", "AFIS", "CTAF", "UNICOM", "MULTICOM", "A/G", "RADIO",
             "INFO", "APP", "DEP", "CTR", "FSS", "OTHER"]
_COM_ALIASES = {
    # LNM (MSFS) codes
    "C": "CLR", "G": "GND", "T": "TWR", "UC": "UNICOM", "UNI": "UNICOM", "MC": "MULTICOM", "A": "APP", "D": "DEP",
    # OurAirports codes
    "CLD": "CLR", "DEL": "CLR", "CLNC": "CLR", "TOWER": "TWR", "A/D": "TWR", "UNIC": "UNICOM", "CNTR": "CTR",
    "ACC": "CTR", "ARR": "APP", "DIR": "APP", "TCA": "APP", "RDR": "APP", "RDO": "RADIO", "A/A": "A/G",
    "FIS": "INFO", "ATF": "CTAF", "MF": "CTAF",
}


def com_type(code: str) -> str:
    c = (code or "").strip().upper()
    c = _COM_ALIASES.get(c, c)
    return c if c in COM_ORDER else "OTHER"


def com_sort_key(t: str) -> int:
    return COM_ORDER.index(t) if t in COM_ORDER else len(COM_ORDER)


def group_coms(items: list[tuple[str, str, str]]) -> list[dict]:
    """[(type, "118.100", name)] -> [{type, list}] in COM_ORDER, duplicates removed."""
    groups: dict[str, list[dict]] = {}
    for t, f, name in items:
        lst = groups.setdefault(com_type(t), [])
        if not any(x["f"] == f and x["name"] == (name or "") for x in lst):
            lst.append({"f": f, "name": name or ""})
    return [{"type": k, "list": v} for k, v in sorted(groups.items(), key=lambda kv: com_sort_key(kv[0]))]


def mhz(value_mhz: float) -> str:
    return f"{value_mhz:.3f}"


# ---- runway surfaces --------------------------------------------------------------------------
HARD = {"Asphalt", "Concrete", "Bituminous", "Tarmac", "Macadam", "Brick", "Paved"}
_SURF_LNM = {"A": "Asphalt", "B": "Bituminous", "C": "Concrete", "CE": "Concrete", "T": "Tarmac", "M": "Macadam",
             "BR": "Brick", "G": "Grass", "D": "Dirt", "GR": "Gravel", "S": "Sand", "CL": "Clay", "CR": "Coral",
             "SH": "Shale", "W": "Water", "SN": "Snow", "I": "Ice", "PL": "Planks", "SM": "Steel mats",
             "OT": "Oil treated"}
# free-text surfaces (OurAirports): first matching keyword wins, so "ASPH-TURF" is Asphalt
_SURF_WORDS = [
    (r"^(ASP|ASPH|ASPHALT|BIT|BITUMEN|TAR|TARMAC|BLACKTOP|PEM|PAVED|PAV)\b", "Asphalt"),
    (r"^(CON|CONC|CONCRETE|COP|PER|CEMENT)\b", "Concrete"),
    (r"^(TURF|GRS|GRASS|GRE|SOD|G)\b", "Grass"),
    (r"^(GVL|GRVL|GRV|GRAVEL|GRAV|CRUSHED)\b", "Gravel"),
    (r"^(DIRT|EARTH|GROUND|TER|CLAY|LATERITE|SOIL|N)\b", "Dirt"),
    (r"^(WATER|WAT|W)\b", "Water"),
    (r"^(SAND|S)\b", "Sand"),
    (r"^(SNOW|ICE)\b", "Snow"),
    (r"^(MATS|MET|METAL|PSP|STEEL)\b", "Steel mats"),
    (r"^(WOOD|PLANKS)\b", "Planks"),
    (r"^(CORAL)\b", "Coral"),
]


def surface_lnm(code: str) -> tuple[str, bool]:
    s = _SURF_LNM.get((code or "").upper(), code or "Unknown")
    return s, s in HARD


def surface_text(text: str) -> tuple[str, bool]:
    t = (text or "").strip().upper().replace("/", " ").replace("-", " ")
    for pattern, name in _SURF_WORDS:
        if re.search(pattern, t):
            return name, name in HARD
    return "Unknown", False


# ---- countries --------------------------------------------------------------------------------
@lru_cache(maxsize=1)
def _regions() -> dict[str, str]:
    return json.loads((Path(__file__).with_name("icao_regions.json")).read_text(encoding="utf-8"))


def country_for_ident(ident: str) -> str:
    """Country from the ICAO prefix (table generated from OurAirports by scripts/gen_icao_regions.py)."""
    ident = (ident or "").upper()
    t = _regions()
    return t.get(ident[:2]) or t.get(ident[:1]) or ""
