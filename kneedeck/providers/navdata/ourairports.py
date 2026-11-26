"""OurAirports (public domain, https://ourairports.com): real-world airports, runways, frequencies, navaids.

Works for everyone without any simulator tool. No ILS, approaches or airspaces. Data is downloaded on
request ("Download" button), imported into <data>/cache/ourairports/ourairports.sqlite and used offline.
Magnetic variation: World Magnetic Model (OurAirports has none for airports, and navaid values are often decades old).
"""

from __future__ import annotations

import csv
import io
import os
import sqlite3
import time
import urllib.request
from pathlib import Path

from ... import __version__
from ...core.geo import bbox_around, magnetic
from ...core.magvar import wmm_magvar
from ...core.navmodel import group_coms, mhz, surface_text
from ...schema import Field
from ..base import OK, WARNING, Health, register
from . import NavdataProvider

DEFAULT_URL = "https://davidmegginson.github.io/ourairports-data/"
FILES = ("countries", "airports", "runways", "airport-frequencies", "navaids")

SCHEMA = """
create table country (code text primary key, name text);
create table airport (id integer primary key, ident text, icao text, gps text, name text, city text,
                      country text, lat real, lon real, elev real, type text, longest integer default 0,
                      hard integer default 0);
create table runway (airport_id integer, len integer, width integer, surface text, closed integer,
                     le text, he text, le_hdg real, he_hdg real);
create table freq (airport_id integer, type text, name text, mhz real);
create table navaid (ident text, name text, type text, khz integer, lat real, lon real, country text, magvar real);
"""
INDEXES = """
create index airport_ident on airport(ident); create index airport_icao on airport(icao);
create index airport_gps on airport(gps); create index airport_pos on airport(lat, lon);
create index airport_name on airport(name); create index runway_apt on runway(airport_id);
create index freq_apt on freq(airport_id); create index navaid_ident on navaid(ident);
create index navaid_pos on navaid(lat, lon);
"""
_SIZE = {"large_airport": 3, "medium_airport": 2, "small_airport": 1, "seaplane_base": 0, "heliport": 0,
         "balloonport": 0, "closed": -1}


def _num(v: str, cast=float):
    try:
        return cast(float(v)) if v not in ("", None) else None
    except ValueError:
        return None


@register
class OurAirports(NavdataProvider):
    id = "ourairports"
    name = "OurAirports"
    description = "prov.oa.desc"
    capabilities = frozenset({"airports", "runways", "frequencies", "navaids", "search", "map"})
    default_enabled = True
    actions = (("download", "prov.oa.download"),)
    fields = (
        Field("url", "url", "prov.oa.url", DEFAULT_URL, help="prov.oa.url.help"),
        Field("heliports", "bool", "prov.oa.heliports", False),
    )

    @property
    def db_path(self) -> Path:
        return self.settings.data_dir / "cache" / "ourairports" / "ourairports.sqlite"

    def _con(self) -> sqlite3.Connection | None:
        p = self.db_path
        if not p.is_file():
            return None
        return sqlite3.connect("file:" + p.as_posix() + "?mode=ro", uri=True, check_same_thread=False)

    def health(self) -> Health:
        con = self._con()
        if con is None:
            return Health(WARNING, "prov.oa.h.none")
        try:
            n = con.execute("select count(*) from airport").fetchone()[0]
        finally:
            con.close()
        age = time.strftime("%Y-%m-%d", time.localtime(self.db_path.stat().st_mtime))
        return Health(OK, "prov.oa.h.ok", {"n": n, "date": age})

    # ---- download and import --------------------------------------------------------------------
    def run_action(self, name, progress) -> str:
        if name != "download":
            raise NotImplementedError(name)
        base = self.options["url"].rstrip("/") + "/"
        texts = {}
        for i, f in enumerate(FILES, 1):
            progress("prov.oa.t.download", file=f + ".csv", i=i, total=len(FILES))
            req = urllib.request.Request(base + f + ".csv", headers={"User-Agent": f"kneedeck/{__version__}"})
            with urllib.request.urlopen(req, timeout=120) as r:
                texts[f] = r.read().decode("utf-8", errors="replace")
        progress("prov.oa.t.import")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.db_path.with_suffix(".tmp")
        if tmp.exists():
            tmp.unlink()
        n = build_database(tmp, texts)
        os.replace(tmp, self.db_path)
        return "prov.oa.t.done", {"n": n}

    # ---- airports -------------------------------------------------------------------------------
    def _find(self, con, icao: str):
        cond = "" if self.options["heliports"] else " and type not in ('heliport', 'balloonport')"
        for col in ("icao", "ident", "gps"):
            r = con.execute(f"""select a.id, a.ident, a.icao, a.name, a.city, c.name, a.lat, a.lon, a.elev
                                from airport a left join country c on c.code = a.country
                                where a.{col}=? and a.type != 'closed'{cond} order by a.hard desc limit 1""",
                            (icao,)).fetchone()
            if r:
                return r
        return None

    def airport(self, icao: str) -> dict | None:
        con = self._con()
        if con is None:
            return None
        try:
            a = self._find(con, icao)
            if not a:
                return None
            mv = wmm_magvar(a[6], a[7])
            coms = group_coms([(t, mhz(f), n) for t, n, f in
                               con.execute("select type, name, mhz from freq where airport_id=? order by mhz", (a[0],))])
            rwys = []
            for length, width, surf, le, he, lh, hh in con.execute(
                    """select len, width, surface, le, he, le_hdg, he_hdg from runway
                       where airport_id=? and closed=0 order by len desc""", (a[0],)):
                name, hard = surface_text(surf)
                if lh is None and he is not None and hh is not None:
                    lh = (hh + 180) % 360
                if hh is None and lh is not None:
                    hh = (lh + 180) % 360
                rwys.append({"ends": [le or "", he or ""], "len": length or 0, "width": width or 0,
                             "surf": name, "hard": hard,
                             "hdg": [magnetic(lh, mv) if lh is not None else None,
                                     magnetic(hh, mv) if hh is not None else None],
                             "thdg": [round(lh, 1) if lh is not None else None, round(hh, 1) if hh is not None else None],
                             "ils": []})
            return {"icao": icao, "ident": a[1], "name": a[3], "city": a[4] or "", "country": a[5] or "",
                    "elev": round(a[8]) if a[8] is not None else None, "ta": None, "fuel": [],
                    "lat": a[6], "lon": a[7], "magvar": mv, "coms": coms, "rwys": rwys, "apps": [],
                    "source": self.id}
        finally:
            con.close()

    def magvar(self, lat, lon) -> float | None:
        return wmm_magvar(lat, lon)

    # ---- search / locate ------------------------------------------------------------------------
    def search(self, q, limit) -> dict:
        con = self._con()
        if con is None:
            return {"airports": [], "navaids": [], "atc": []}
        up, like = q.upper(), f"%{q}%"
        cond = "" if self.options["heliports"] else " and a.type not in ('heliport', 'balloonport')"
        try:
            rows = con.execute(f"""select coalesce(nullif(a.icao, ''), nullif(a.gps, ''), a.ident), a.name, a.city, c.name, a.lat, a.lon
                                   from airport a left join country c on c.code = a.country
                                   where a.type != 'closed'{cond} and (a.icao like ? or a.ident like ? or a.name like ?
                                   or a.city like ?) order by a.hard desc, a.longest desc limit 300""",
                               (up + "%", up + "%", like, like)).fetchall()
            airports = [{"icao": r[0], "name": r[1], "city": r[2] or "", "country": r[3] or "", "lat": r[4], "lon": r[5]}
                        for r in rows]
            navs = []
            for r in con.execute("""select n.ident, n.name, n.type, n.khz, n.lat, n.lon, c.name from navaid n
                                    left join country c on c.code = n.country
                                    where n.ident like ? or n.name like ? limit 200""", (up + "%", like)):
                vhf = not r[2].startswith("NDB")
                navs.append({"kind": _kind(r[2]), "ident": r[0], "name": r[1] or "",
                             "freq": f"{r[3] / 1000:.2f}" if vhf else f"{r[3]:g}", "unit": "MHz" if vhf else "kHz",
                             "region": "", "country": r[6] or "", "lat": r[4], "lon": r[5]})
        finally:
            con.close()
        return {"airports": airports, "navaids": navs, "atc": []}

    def locate(self, ident) -> list[dict]:
        con = self._con()
        if con is None:
            return []
        try:
            a = self._find(con, ident)
            if a:
                return [{"lat": a[6], "lon": a[7], "kind": "airport", "name": a[3]}]
            return [{"lat": r[0], "lon": r[1], "kind": _kind(r[2]), "name": r[3] or ""}
                    for r in con.execute("select lat, lon, type, name from navaid where ident=?", (ident,))]
        finally:
            con.close()

    def vors(self, lat=None, lon=None, radius_nm=180, ident=None) -> list[dict]:
        con = self._con()
        if con is None:
            return []
        sql = "select ident, name, lat, lon, khz, magvar, type from navaid where type not like 'NDB%' and "
        try:
            if ident:
                rows = con.execute(sql + "ident=?", (ident,)).fetchall()
            else:
                s, w, n, e = bbox_around(lat, lon, radius_nm)
                rows = con.execute(sql + "lat between ? and ? and lon between ? and ?", (s, n, w, e)).fetchall()
        finally:
            con.close()
        return [{"id": r[0], "name": r[1] or "", "lat": r[2], "lon": r[3], "freq": f"{r[4] / 1000:.2f}",
                 "magvar": r[5], "dme_only": r[6] in ("DME", "TACAN")} for r in rows]

    # ---- map ------------------------------------------------------------------------------------
    def map_features(self, s, w, n, e, z, layers) -> dict | None:
        con = self._con()
        if con is None:
            return None
        out: dict = {}
        box = (s, n, w, e)
        try:
            if "apt" in layers:
                cond = ("hard = 1 and longest >= 8000" if z <= 6 else "hard = 1 and longest >= 5000" if z == 7 else
                        "hard = 1" if z == 8 else "type not in ('heliport', 'balloonport', 'closed')")
                out["apt"] = [{"id": r[0], "name": r[1], "lat": r[2], "lon": r[3], "rwy": r[4], "hard": bool(r[5]),
                               "elev": round(r[6] or 0), "twr": f"{r[7]:.3f}" if r[7] else "", "atis": ""}
                              for r in con.execute(f"""select coalesce(nullif(icao, ''), nullif(gps, ''), ident), name, lat, lon, longest,
                                                       hard, elev,
                                                       (select max(mhz) from freq f where f.airport_id = airport.id
                                                        and (upper(f.type) like 'TWR%' or upper(f.type) like 'TOWER%'))
                                                       from airport where lat between ? and ?
                                                       and lon between ? and ? and {cond}
                                                       order by longest desc limit {150 if z <= 6 else 300}""", box)]
            if "vor" in layers and z >= 6:
                out["vor"] = [{"id": r[0], "name": r[1], "lat": r[2], "lon": r[3], "freq": f"{r[4] / 1000:.2f}",
                               "kind": _kind(r[5])}
                              for r in con.execute("""select ident, name, lat, lon, khz, type from navaid
                                                      where type not like 'NDB%' and lat between ? and ?
                                                      and lon between ? and ? limit 400""", box)]
            if "ndb" in layers and z >= 7:
                out["ndb"] = [{"id": r[0], "name": r[1], "lat": r[2], "lon": r[3], "freq": f"{r[4]:g}"}
                              for r in con.execute("""select ident, name, lat, lon, khz from navaid
                                                      where type like 'NDB%' and lat between ? and ?
                                                      and lon between ? and ? limit 400""", box)]
        finally:
            con.close()
        return out


def _kind(t: str) -> str:
    t = (t or "").upper()
    if t.startswith("NDB"):
        return "NDB"
    if t == "TACAN":
        return "TACAN"
    if t == "DME":
        return "DME"
    return "VORTAC" if t == "VORTAC" else "VOR-DME" if t == "VOR-DME" else "VOR"


def build_database(path: Path, texts: dict[str, str]) -> int:
    """Import the OurAirports CSV texts into a new sqlite file. Returns the number of airports."""
    con = sqlite3.connect(path)
    try:
        con.executescript(SCHEMA)

        def rows(name):
            return csv.DictReader(io.StringIO(texts[name]))

        con.executemany("insert into country values (?, ?)", ((r["code"], r["name"]) for r in rows("countries")))
        con.executemany("insert into airport (id, ident, icao, gps, name, city, country, lat, lon, elev, type) "
                        "values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        ((int(r["id"]), r["ident"].upper(), (r.get("icao_code") or "").upper(), (r["gps_code"] or "").upper(),
                          r["name"], r["municipality"], r["iso_country"], _num(r["latitude_deg"]), _num(r["longitude_deg"]),
                          _num(r["elevation_ft"]), r["type"]) for r in rows("airports")))
        rw = []
        for r in rows("runways"):
            if not r["airport_ref"]:
                continue
            _surf, hard = surface_text(r["surface"])
            rw.append((int(r["airport_ref"]), _num(r["length_ft"], int), _num(r["width_ft"], int), r["surface"],
                       1 if r["closed"] == "1" else 0, r["le_ident"], r["he_ident"],
                       _num(r["le_heading_degT"]), _num(r["he_heading_degT"]), hard))
        con.executemany("insert into runway values (?, ?, ?, ?, ?, ?, ?, ?, ?)", (x[:9] for x in rw))
        # longest runway and "has a hard runway" per airport, for the map filters
        best: dict[int, list] = {}
        for x in rw:
            if x[4]:
                continue
            b = best.setdefault(x[0], [0, 0])
            b[0] = max(b[0], x[1] or 0)
            b[1] = b[1] or int(x[9])
        con.executemany("update airport set longest=?, hard=? where id=?", ((v[0], v[1], k) for k, v in best.items()))
        con.executemany("insert into freq values (?, ?, ?, ?)",
                        ((int(r["airport_ref"]), r["type"], r["description"], _num(r["frequency_mhz"]))
                         for r in rows("airport-frequencies") if r["airport_ref"] and _num(r["frequency_mhz"])))
        con.executemany("insert into navaid values (?, ?, ?, ?, ?, ?, ?, ?)",
                        ((r["ident"].upper(), r["name"], r["type"], _num(r["frequency_khz"], int), _num(r["latitude_deg"]),
                          _num(r["longitude_deg"]), r["iso_country"], _num(r["magnetic_variation_deg"]))
                         for r in rows("navaids") if _num(r["latitude_deg"]) is not None))
        con.executescript(INDEXES)
        con.commit()
        return con.execute("select count(*) from airport").fetchone()[0]
    finally:
        con.close()
