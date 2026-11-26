"""Tour module (DESIGN.md §11, P6): a long series of legs, progress computed from the logbook.

Legs: imported CSV, kept in <data>/tour/tour.csv. Columns (English or Italian names, ";" or "," separated):
    number|numero, group|continente, dep|partenza, arr|arrivo, alt1|alternato_1, alt2|alternato_2, notes|note
Optional leg details (columns in the same file, or a separate file matched by leg number, P6d):
    waypoints   "ID: lat, lon | ID: lat, lon"    poi  points of interest, "+" separated
    nm, minutes, altitude (ft), checks ("; " separated)
Files: CSV or Excel .xlsx (first sheet), e.g. the old EFB's Africa_tratte_alternati.xlsx.
Progress: the Little Navmap logbook (on this PC, or the copy the agent sends to <data>/sync).
Status of a leg:
    flown   a logbook flight dep -> arr, or a note "not recorded" / "non registrata", or decided "flown"
    decide  a flight left from dep but landed elsewhere and the user hasn't decided yet
    repeat  decided "to repeat";  todo  everything else
"""

from __future__ import annotations

import csv
import datetime
import io
import json
import os
import re
import sqlite3
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from ...providers.navdata.lnm import lnm_db_dir

COLS = {
    "n": ("number", "numero", "n", "leg"),
    "group": ("group", "continente", "continent", "gruppo"),
    "dep": ("dep", "partenza", "from", "departure", "da"),
    "arr": ("arr", "arrivo", "to", "arrival", "destination", "a"),
    "alt1": ("alt1", "alternato_1", "alternate_1", "alternate", "alternato 1", "alternate 1"),
    "alt2": ("alt2", "alternato_2", "alternate_2", "alternato 2", "alternate 2"),
    "notes": ("notes", "note", "remarks"),
}
DETAIL_COLS = {
    "wpts": ("waypoints", "waypoint", "waypoint (id: lat, lon)"),
    "poi": ("poi", "points of interest", "punti di interesse"),
    "nm": ("nm", "distance", "distance_nm"),
    "min": ("min", "minutes", "minuti", "time_min"),
    "alt": ("altitude", "altitude_ft", "quota", "quota vfr (ft)", "vfr altitude (ft)"),
    "checks": ("checks", "verifica", "verifica msfs 2020", "msfs check"),
}
DETAIL_KEYS = tuple(DETAIL_COLS)
_ICAO = re.compile(r"^[A-Z0-9]{3,4}$")
_WPT = re.compile(r"\s*([\w-]+)\s*:\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)")
NOT_RECORDED = ("not recorded", "non registrata")


class TourError(ValueError):
    pass


OWN_ID = 1_000_000        # flights of Kneedeck's own logbook: id + OWN_ID, so they never clash with LNM's


def own_row(f: dict, track: list[list]) -> dict:
    """A flight of the own logbook as a Little Navmap logbook row (for logbook.csv / the flown-tracks KMZ)."""
    import datetime
    pts = "".join(f'<trkpt lat="{p[1]}" lon="{p[2]}"><ele>{p[3] * 0.3048:.1f}</ele>'
                  f'<time>{datetime.datetime.fromtimestamp(p[0], datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")}</time></trkpt>'
                  for p in track)
    gpx = f'<gpx xmlns="http://www.topografix.com/GPX/1/1"><trk><trkseg>{pts}</trkseg></trk></gpx>' if track else None
    return {"logbook_id": OWN_ID + f["id"], "aircraft_name": f.get("aircraft") or "", "aircraft_registration": "",
            "departure_ident": f["dep"], "departure_name": f.get("dep_name") or "", "destination_ident": f.get("arr") or "",
            "destination_name": f.get("arr_name") or "", "departure_time": (f.get("takeoff") or f["block_off"]).replace("Z", ""),
            "destination_time": (f.get("landing") or f.get("block_on") or "").replace("Z", ""),
            "distance_flown": float(f.get("nm") or 0), "simulator": "Kneedeck", "description": "Kneedeck logbook",
            "flightplan": None, "aircraft_trail": gpx}


def _nkey(n: str):
    m = re.match(r"(\d+)", n)
    return (int(m.group(1)) if m else 1 << 30, n)


def _cell(v) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return "" if v is None else str(v)


def _col_index(ref: str) -> int | None:
    m = re.match(r"[A-Z]+", ref or "")
    if not m:
        return None
    n = 0
    for ch in m.group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def read_xlsx(data: bytes) -> list[list[str]]:
    """Rows of the first sheet of an .xlsx, values only (no dependency on openpyxl)."""
    m = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    r_id = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rid = wb.find(f"{m}sheets/{m}sheet").get(r_id)
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        target = next(r.get("Target") for r in rels if r.get("Id") == rid)
        path = target.lstrip("/") if target.startswith("/") else "xl/" + target
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(f"{m}si"):
                shared.append("".join(t.text or "" for t in si.iter(f"{m}t")))
        sheet = ET.fromstring(z.read(path))
    except (zipfile.BadZipFile, KeyError, StopIteration, AttributeError, ET.ParseError) as e:
        raise TourError("not a readable Excel file") from e
    rows = []
    for row in sheet.iter(f"{m}row"):
        out: list[str] = []
        for c in row.findall(f"{m}c"):
            col = _col_index(c.get("r", ""))
            if col is None:
                col = len(out)
            t, v = c.get("t"), c.findtext(f"{m}v")
            if t == "s" and v is not None:
                val = shared[int(v)]
            elif t == "inlineStr":
                val = "".join(x.text or "" for x in c.iter(f"{m}t"))
            elif t in ("str", "b", "e") or v is None:
                val = v or ""
            else:
                try:
                    val = _cell(float(v))
                except ValueError:
                    val = v
            if col >= len(out):
                out += [""] * (col - len(out) + 1)
            out[col] = val
        rows.append(out)
    return rows


def read_table(data: bytes) -> list[dict]:
    """CSV (";" or "," separated) or .xlsx -> list of {header: value}."""
    if data[:2] == b"PK":
        grid = [r for r in read_xlsx(data) if any(c.strip() for c in r)]
        if not grid:
            raise TourError("empty file")
        hdr = [h.strip() for h in grid[0]]
        return [{h: (r[k] if k < len(r) else "") for k, h in enumerate(hdr) if h} for r in grid[1:]]
    text = data.decode("utf-8-sig", errors="replace").lstrip("﻿")
    first = text.splitlines()[0] if text.strip() else ""
    delim = ";" if first.count(";") >= first.count(",") else ","
    return list(csv.DictReader(io.StringIO(text), delimiter=delim))


def _columns(rows: list[dict], table: dict) -> dict:
    hdr = {h.strip().lower(): h for h in rows[0] if h} if rows else {}
    return {k: next((hdr[a] for a in aliases if a in hdr), None) for k, aliases in table.items()}


def _num(v: str):
    try:
        f = float(v.replace(",", "."))
    except ValueError:
        return None
    return int(f) if f.is_integer() else f


def _details(r: dict, col: dict) -> dict:
    def g(k):
        return (r.get(col[k]) or "").strip() if col[k] else ""
    d: dict = {}
    wpts = [{"id": mt.group(1), "lat": float(mt.group(2)), "lon": float(mt.group(3))}
            for w in g("wpts").split("|") if (mt := _WPT.match(w))]
    if wpts:
        d["wpts"] = wpts
    if g("poi"):
        d["poi"] = [x.strip() for x in g("poi").split("+") if x.strip()]
    for k in ("nm", "min", "alt"):
        if (v := _num(g(k))) is not None:
            d[k] = v
    if g("checks"):
        d["checks"] = [x.strip() for x in g("checks").split(";") if x.strip()]
    return d


def _code(v: str) -> str:
    """An alternate column may hold "DA14 Mostaganem - 25 nm ..." (old xlsx): keep the code."""
    w = v.strip().split()[0].upper() if v.strip() else ""
    return w if _ICAO.match(w) else ""


def parse_rows(rows: list[dict]) -> list[dict]:
    if not rows:
        raise TourError("empty file")
    col, dcol = _columns(rows, COLS), _columns(rows, DETAIL_COLS)
    if not col["dep"] or not col["arr"]:
        raise TourError("needs at least the departure and arrival columns (dep/arr or partenza/arrivo)")
    legs = []
    for i, r in enumerate(rows, 1):
        def g(k, r=r):
            return (r.get(col[k]) or "").strip() if col[k] else ""
        dep, arr = g("dep").upper(), g("arr").upper()
        if not dep or not arr:
            continue
        leg = {"n": g("n") or str(i), "group": g("group"), "dep": dep, "arr": arr,
               "alts": [c for c in (_code(g("alt1")), _code(g("alt2"))) if c],
               "notes": [x.strip() for x in g("notes").split(";") if x.strip()]}
        leg.update(_details(r, dcol))
        legs.append(leg)
    if not legs:
        raise TourError("no legs found")
    return legs


def parse_csv(text: str) -> list[dict]:
    return parse_rows(read_table(text.encode("utf-8")))


def parse_details(data: bytes) -> dict[str, dict]:
    """Leg number -> details, from a file with a leg number column and at least one detail column."""
    rows = read_table(data)
    if not rows:
        raise TourError("empty file")
    col, dcol = _columns(rows, COLS), _columns(rows, DETAIL_COLS)
    if not col["n"]:
        raise TourError("needs a leg number column (number/numero/N)")
    if not any(dcol.values()):
        raise TourError("no detail columns found (waypoints, points of interest, nm, minutes, altitude)")
    out = {}
    for r in rows:
        n = (r.get(col["n"]) or "").strip()
        d = _details(r, dcol)
        if n and d:
            if col["dep"] and col["arr"]:
                d["dep"] = (r.get(col["dep"]) or "").strip().upper()
                d["arr"] = (r.get(col["arr"]) or "").strip().upper()
            out[n] = d
    if not out:
        raise TourError("no leg details found")
    return out


def utc(ts: str | None) -> str:
    """A logbook time ("2026-11-24T22:10:45.903+01:00", "...Z", or naive = UTC) as "YYYY-MM-DDTHH:MM:SSZ"."""
    if not ts:
        return ""
    try:
        d = datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return ts[:19] + "Z"
    if d.tzinfo is not None:
        d = d.astimezone(datetime.UTC).replace(tzinfo=None)
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


class Tour:
    """One tour: its legs, details, decisions and progress. Lives in `<data>/tours/<id>/` (see tours.Tours, which
    also decides which logbook flights belong to it: `owns`)."""

    def __init__(self, folder: Path, data_dir: Path, tid: str = "tour"):
        self.dir = folder
        self.id = tid
        self.data_dir = data_dir
        self.own = None                       # Kneedeck's own logbook (modules.logbook.recorder.Recorder), set by the app
        self.source = lambda: "lnm"           # "lnm" | "kneedeck" | "both": where progress comes from (Tour setting)
        self.owns = lambda f: True            # does this logbook flight belong to this tour? (set by Tours)

    # ---- files --------------------------------------------------------------------------------
    @property
    def csv_path(self) -> Path:
        return self.dir / "tour.csv"

    @property
    def legs_path(self) -> Path:
        return self.dir / "tour.json"

    @property
    def decisions_path(self) -> Path:
        return self.dir / "decisions.json"

    def exists(self) -> bool:
        return self.legs_path.is_file() or self.csv_path.is_file()

    @property
    def details_path(self) -> Path:
        return self.dir / "details.json"

    def _write(self, path: Path, text: str) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)

    def import_csv(self, data: bytes) -> int:
        """Tour file (CSV or .xlsx). Stored as tour.json (the parsed legs) so both formats read back the same."""
        return self.set_legs(parse_rows(read_table(data)))       # validates

    def set_legs(self, legs: list[dict]) -> int:
        """Replace the legs; the previous list is kept as tour.json.bak."""
        if self.legs_path.is_file():
            self.dir.mkdir(parents=True, exist_ok=True)
            os.replace(self.legs_path, self.legs_path.with_name("tour.json.bak"))
        self._write(self.legs_path, json.dumps(legs, ensure_ascii=False, indent=0))
        if self.csv_path.is_file():
            self.csv_path.unlink()               # earlier Kneedeck versions kept the CSV itself
        return len(legs)

    def import_details(self, data: bytes) -> dict:
        """Details matched to the legs by number (like the old EFB did with its xlsx). Replaces earlier details."""
        det = parse_details(data)
        legs = {leg["n"]: leg for leg in self._raw_legs()}
        matched = [n for n in det if n in legs]
        mismatch = [n for n in matched
                    if det[n].get("dep") and (det[n]["dep"], det[n]["arr"]) != (legs[n]["dep"], legs[n]["arr"])]
        self._write(self.details_path, json.dumps(det, ensure_ascii=False, indent=0))
        return {"rows": len(det), "matched": len(matched), "unmatched": sorted(set(det) - set(legs), key=_nkey),
                "different_airports": sorted(mismatch, key=_nkey)}

    def details(self) -> dict:
        try:
            return json.loads(self.details_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _raw_legs(self) -> list[dict]:
        if self.legs_path.is_file():
            return json.loads(self.legs_path.read_text(encoding="utf-8"))
        if self.csv_path.is_file():
            return parse_csv(self.csv_path.read_text(encoding="utf-8"))
        return []

    def decisions(self) -> dict:
        try:
            return json.loads(self.decisions_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def set_decision(self, flight_id: int, choice: str | None) -> None:
        d = self.decisions()
        if choice in ("flown", "repeat"):
            d[str(flight_id)] = choice
        else:
            d.pop(str(flight_id), None)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.decisions_path.write_text(json.dumps(d, indent=1), encoding="utf-8")

    # ---- logbook ------------------------------------------------------------------------------
    def logbook_path(self) -> Path | None:
        for p in (lnm_db_dir() / "little_navmap_logbook.sqlite", self.data_dir / "sync" / "little_navmap_logbook.sqlite"):
            if p.is_file():
                return p
        return None

    def uses(self, which: str) -> bool:
        return self.source() in (which, "both")

    def has_progress(self) -> bool:
        return bool((self.uses("lnm") and self.logbook_path()) or (self.uses("kneedeck") and self.own is not None))

    def own_flights(self) -> list[dict]:
        if not (self.uses("kneedeck") and self.own is not None):
            return []
        return [{"id": OWN_ID + f["id"], "dep": f["dep"].upper(), "arr": (f["arr"] or "").upper(),
                 "date": (f.get("takeoff") or f["block_off"])[:10], "t": utc(f.get("takeoff") or f["block_off"]),
                 "nm": f.get("nm") or 0, "own": True}
                for f in self.own.flights()]

    def logbook_flights(self) -> list[dict]:
        """Every flight of the chosen progress sources, whichever tour it belongs to."""
        own = self.own_flights()
        p = self.logbook_path() if self.uses("lnm") else None
        if p is None:
            return own
        return sorted(self._lnm_flights(p) + own, key=lambda f: f["t"]) if own else self._lnm_flights(p)

    def flights(self) -> list[dict]:
        """The flights of this tour (see Tours.owner)."""
        return [f for f in self.logbook_flights() if self.owns(f)]

    def logbook_rows(self) -> list[dict] | None:
        """Logbook rows (Little Navmap columns) of the chosen sources, for the exports; None when there is no source."""
        from .export import read_logbook
        if not self.has_progress():
            return None
        rows = []
        p = self.logbook_path() if self.uses("lnm") else None
        if p is not None:
            rows += read_logbook(p)
        if self.uses("kneedeck") and self.own is not None:
            rows += [own_row(f, self.own.track_of(f["id"])) for f in self.own.flights()]
        return sorted(rows, key=lambda r: r.get("departure_time") or "")

    def all_flights(self) -> list[dict]:
        """Flights of both logbooks, whatever the progress source: for showing tracks on the map."""
        p = self.logbook_path()
        own = [{"id": OWN_ID + f["id"], "dep": f["dep"].upper(), "arr": (f["arr"] or "").upper(),
                "date": (f.get("takeoff") or f["block_off"])[:10], "t": utc(f.get("takeoff") or f["block_off"])}
               for f in self.own.flights()] if self.own is not None else []
        return [f for f in (self._lnm_flights(p) if p is not None else []) + own if self.owns(f)]

    def track(self, fid: int) -> list[list[float]]:
        """[[lat, lon], ...] of a flight of flights(): LNM logbook trail or own logbook track."""
        if fid >= OWN_ID:
            return [[p[1], p[2]] for p in self.own.track_of(fid - OWN_ID)] if self.own is not None else []
        from .export import gpx_points, unpack
        p = self.logbook_path()
        if p is None:
            return []
        con = sqlite3.connect("file:" + p.as_posix() + "?mode=ro", uri=True)
        try:
            row = con.execute("select aircraft_trail from logbook where logbook_id=?", (fid,)).fetchone()
        finally:
            con.close()
        return [[q[2], q[1]] for q in gpx_points(unpack(row[0]))] if row and row[0] else []

    def _lnm_flights(self, p: Path) -> list[dict]:
        con = sqlite3.connect("file:" + p.as_posix() + "?mode=ro", uri=True)
        try:
            return [{"id": r[0], "dep": (r[1] or "").upper(), "arr": (r[2] or "").upper(), "date": (r[3] or "")[:10],
                     "t": utc(r[3]), "nm": round(r[4] or 0)}
                    for r in con.execute("""select logbook_id, departure_ident, destination_ident, departure_time,
                                            distance_flown from logbook order by departure_time""")]
        finally:
            con.close()

    # ---- legs with status ---------------------------------------------------------------------
    def legs(self, aliases: dict[str, str] | None = None) -> list[dict]:
        """`aliases`: real ICAO -> ident in the logbook/sim (e.g. FLLS -> FLKK)."""
        if not self.exists():
            return []
        legs = self._raw_legs()
        det = self.details()
        for leg in legs:          # details imported separately fill what the tour file leaves out
            for k, v in det.get(leg["n"], {}).items():
                if k in DETAIL_KEYS and not leg.get(k):
                    leg[k] = v
        al = aliases or {}
        flights, dec = self.flights(), self.decisions()
        used: set[int] = set()

        def same(code: str, ident: str) -> bool:
            return ident in (code, al.get(code, code))

        for leg in legs:      # exact flights dep -> arr
            leg["flights"] = [f for f in flights if same(leg["dep"], f["dep"]) and same(leg["arr"], f["arr"]) and f["id"] not in used]
            used.update(f["id"] for f in leg["flights"])
        for leg in legs:      # flights that left from here but landed elsewhere
            leg["other"] = []
            if leg["flights"]:
                continue
            for f in flights:
                if f["id"] not in used and same(leg["dep"], f["dep"]):
                    used.add(f["id"])
                    leg["other"].append(dict(f, decision=dec.get(str(f["id"]))))
        for leg in legs:
            ds = [f["decision"] for f in leg["other"]]
            if leg["flights"] or any(m in x.lower() for x in leg["notes"] for m in NOT_RECORDED) or "flown" in ds:
                leg["status"] = "flown"
            elif None in ds:
                leg["status"] = "decide"
            elif "repeat" in ds:
                leg["status"] = "repeat"
            else:
                leg["status"] = "todo"
        nxt = next((leg for leg in legs if leg["status"] != "flown"), None)
        for leg in legs:
            leg["next"] = leg is nxt
        return legs
