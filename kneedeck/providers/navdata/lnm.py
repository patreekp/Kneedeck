"""Little Navmap database (read-only): the scenery data of the user's simulator, with approaches and airspaces.

Works with any database LNM builds (MSFS 2020/2024, X-Plane, P3D/FSX, Navigraph). The file is opened
read-only; on a Docker server it usually arrives through sync (DESIGN.md §3, P3).
"""

from __future__ import annotations

import os
import sqlite3
import struct
from pathlib import Path

from ...core.geo import bbox_around, gc_nm, magnetic, point_in_polygon, simplify
from ...core.navmodel import country_for_ident, group_coms, surface_lnm
from ...schema import Field
from ..base import ERROR, OK, WARNING, Health, register
from . import NavdataProvider
import itertools

def _vor_kind(dme_only, typ: str | None, has_dme) -> str:
    """LNM vor.type: H / L / T (high, low, terminal VOR), VTH / VTL / VTT (VORTAC), TC (TACAN)."""
    t = (typ or "").upper()
    if t.startswith("VT"):
        return "VORTAC"
    if t == "TC":
        return "TACAN"
    if dme_only:
        return "DME"
    return "VOR-DME" if has_dme else "VOR"


APP_TYPE = {"GPS": "RNAV", "RNAV": "RNAV", "VORDME": "VOR/DME", "NDBDME": "NDB/DME", "LOCB": "LOC BC", "TCN": "TACAN"}
ASP_TYPES = {"C": "ATC sector", "CA": "Class A", "CB": "Class B", "CC": "Class C", "CD": "Class D", "CE": "Class E",
             "CF": "Class F", "CG": "Class G", "DA": "Danger", "P": "Prohibited", "R": "Restricted", "M": "MOA",
             "AL": "Alert", "W": "Warning", "TR": "Training"}
ASP_GROUP = {"C": "atc", "CA": "ctl", "CB": "ctl", "CC": "ctl", "CD": "ctl", "CE": "ctl", "CF": "ctl", "CG": "ctl",
             "DA": "sua", "P": "sua", "R": "sua", "M": "sua", "AL": "sua", "W": "sua", "TR": "sua"}
# database files of LNM, most specific first (msfs24 before msfs)
# Simulator databases only: little_navmap_navigraph.sqlite is left out on purpose, LNM ships an old AIRAC
# (e.g. 1801) and it would win over current data. It can still be chosen by setting the path.
SIM_DBS = ("little_navmap_msfs24.sqlite", "little_navmap_msfs.sqlite", "little_navmap_xp12.sqlite",
           "little_navmap_xp11.sqlite", "little_navmap_p3dv6.sqlite", "little_navmap_p3dv5.sqlite",
           "little_navmap_p3dv4.sqlite", "little_navmap_fsx.sqlite")


def lnm_db_dir() -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "ABarthel" / "little_navmap_db"
    return Path.home() / ".config" / "ABarthel" / "little_navmap_db"


def autodetect_db(settings=None) -> Path | None:
    """The most recently updated simulator database of LNM on this machine; if there is none, the one the
    agent sent to <data>/sync (Docker / home server case)."""
    for d in [lnm_db_dir()] + ([settings.data_dir / "sync"] if settings is not None else []):
        found = [d / n for n in SIM_DBS if (d / n).is_file()]
        if found:
            return max(found, key=lambda p: p.stat().st_mtime)
    return None


def _vhf(v: int | None) -> str:
    """LNM stores VHF (VOR, ILS, airport COM in boundary/airport tables) in kHz."""
    return f"{v / 1000:.3f}" if v else ""


def _polygon(blob: bytes) -> list[tuple[float, float]]:
    """Boundary geometry: int32 big-endian point count, then float32 lon, lat."""
    n = struct.unpack(">i", blob[:4])[0]
    v = struct.unpack(">" + "f" * (2 * n), blob[4:4 + 8 * n])
    return list(zip(v[0::2], v[1::2], strict=False))


def _alt(v: float | None, kind: str | None) -> str:
    if v is None:
        return ""
    if v >= 100000:
        return "UNL"
    if kind == "AGL" and v == 0:
        return "GND"
    return f"{round(v)} ft {kind or ''}".strip()


def _parse_aliases(text: str) -> dict[str, str]:
    """"FLLS=FLKK, XXXX=YYYY" -> {"FLLS": "FLKK"}: ICAO code -> ident used in the sim database."""
    out = {}
    for part in (text or "").replace(";", ",").split(","):
        if "=" in part:
            a, b = part.split("=", 1)
            if a.strip() and b.strip():
                out[a.strip().upper()] = b.strip().upper()
    return out


@register
class LittleNavmap(NavdataProvider):
    id = "lnm"
    name = "Little Navmap"
    description = "prov.lnm.desc"
    capabilities = frozenset({"airports", "runways", "frequencies", "ils", "approaches", "navaids", "waypoints",
                              "airspaces", "search", "map"})
    fields = (
        Field("db_path", "path", "prov.lnm.db_path", "", help="prov.lnm.db_path.help"),
        Field("aliases", "text", "prov.lnm.aliases", "", help="prov.lnm.aliases.help"),
    )

    @classmethod
    def default_on(cls, settings) -> bool:
        return autodetect_db(settings) is not None

    def __init__(self, options, settings):
        super().__init__(options, settings)
        self.aliases = _parse_aliases(self.options["aliases"])
        self.reverse = {v: k for k, v in self.aliases.items()}

    # ---- connection -----------------------------------------------------------------------
    @property
    def path(self) -> Path | None:
        p = self.options["db_path"]
        return Path(p) if p else autodetect_db(self.settings)

    def _con(self) -> sqlite3.Connection | None:
        p = self.path
        if not p or not p.is_file():
            return None
        return sqlite3.connect("file:" + p.as_posix() + "?mode=ro", uri=True, check_same_thread=False)

    def _ident(self, icao: str) -> str:
        return self.aliases.get(icao, icao)

    def health(self) -> Health:
        p = self.path
        if p is None:
            return Health(WARNING, "prov.lnm.h.none")
        if not p.is_file():
            return Health(ERROR, "prov.lnm.h.missing", {"path": str(p)})
        try:
            con = self._con()
            try:
                meta = con.execute("select data_source, airac_cycle, last_load_timestamp from metadata").fetchone()
                n = con.execute("select count(*) from airport").fetchone()[0]
            finally:
                con.close()
        except sqlite3.Error as e:
            return Health(ERROR, "prov.lnm.h.bad", {"error": str(e)})
        src, airac, loaded = meta or ("?", None, "")
        return Health(OK, "prov.lnm.h.ok", {"file": p.name, "source": f"{src} AIRAC {airac}" if airac else src,
                                            "n": n, "date": str(loaded)[:10]})

    # ---- airports ---------------------------------------------------------------------------
    def airport(self, icao: str) -> dict | None:
        con = self._con()
        if con is None:
            return None
        ident = self._ident(icao)
        try:
            a = con.execute("""select airport_id, name, city, country, altitude, transition_altitude, mag_var,
                               laty, lonx, has_avgas, has_jetfuel, region from airport where ident=?""",
                            (ident,)).fetchone()
            if not a:
                return None
            aid, mv = a[0], a[6] or 0.0
            coms = group_coms([(t, f"{f / 1_000_000:.3f}", n) for t, f, n in
                               con.execute("select type, frequency, name from com where airport_id=? order by frequency",
                                           (aid,))])
            ils = {}
            for i_id, freq, rwy, hdg in con.execute(
                    "select ident, frequency, loc_runway_name, loc_heading from ils where loc_airport_ident=?", (ident,)):
                ils[rwy] = {"rwy": rwy, "id": i_id, "f": _vhf(freq), "crs": magnetic(hdg or 0, mv)}
            rwys = []
            for length, width, surf, p, s, ph, sh in con.execute("""
                    select r.length, r.width, r.surface, p.name, s.name, p.heading, s.heading
                    from runway r join runway_end p on p.runway_end_id = r.primary_end_id
                                  join runway_end s on s.runway_end_id = r.secondary_end_id
                    where r.airport_id=? order by r.length desc""", (aid,)):
                name, hard = surface_lnm(surf)
                rwys.append({"ends": [p, s], "len": int(length), "width": int(width), "surf": name, "hard": hard,
                             "hdg": [magnetic(ph, mv), magnetic(sh, mv)],
                             "thdg": [round(ph % 360, 1), round(sh % 360, 1)],
                             "ils": [ils[e] for e in (p, s) if e in ils]})
            apps = []
            for t, suf, rwy in con.execute("""select type, suffix, runway_name from approach where airport_id=?
                                              and not (type='GPS' and suffix in ('A','D'))
                                              order by runway_name, type, suffix""", (aid,)):
                nm = APP_TYPE.get(t, t) + (f" {suf}" if suf else "")
                if not any(x["name"] == nm and x["rwy"] == (rwy or "") for x in apps):
                    apps.append({"name": nm, "rwy": rwy or ""})
            return {"icao": icao, "ident": ident, "name": a[1], "city": a[2] or "",
                    "country": a[3] or country_for_ident(icao),
                    "elev": round(a[4] or 0), "ta": round(a[5]) if a[5] else None,
                    "fuel": [x for x, ok in (("AVGAS", a[9]), ("JET A", a[10])) if ok],
                    "lat": a[7], "lon": a[8], "magvar": round(mv, 1),
                    "coms": coms, "rwys": rwys, "apps": apps, "source": self.id}
        finally:
            con.close()

    def magvar(self, lat: float, lon: float) -> float | None:
        con = self._con()
        if con is None:
            return None
        try:
            s, w, n, e = bbox_around(lat, lon, 60)
            rows = con.execute("""select laty, lonx, mag_var from airport where laty between ? and ?
                                  and lonx between ? and ? limit 200""", (s, n, w, e)).fetchall()
        finally:
            con.close()
        if not rows:
            return None
        r = min(rows, key=lambda r: gc_nm((lat, lon), (r[0], r[1])))
        return round(r[2] or 0.0, 1)

    # ---- search / locate ------------------------------------------------------------------
    def search(self, q: str, limit: int) -> dict:
        con = self._con()
        if con is None:
            return {"airports": [], "navaids": [], "atc": []}
        up, like, low = q.upper(), f"%{q}%", q.lower()
        try:
            rows = con.execute("select ident, name, city, laty, lonx from airport where ident like ? order by ident limit 150",
                               (self._ident(up) + "%",)).fetchall()
            rows += con.execute("""select ident, name, city, laty, lonx from airport where (name like ? or city like ?)
                                   and ident not like ? order by (lower(city) = ?) desc, (lower(name) = ?) desc,
                                   length(ident), ident limit 150""", (like, like, up + "%", low, low)).fetchall()
            airports = [{"icao": self.reverse.get(r[0], r[0]), "name": r[1], "city": r[2] or "",
                         "country": country_for_ident(r[0]), "lat": r[3], "lon": r[4]} for r in rows]
            navs = []
            for t, sql in (("VOR", "select ident, name, frequency, region, laty, lonx, dme_only from vor"),
                           ("NDB", "select ident, name, frequency, region, laty, lonx, 0 from ndb")):
                for r in con.execute(sql + " where ident like ? or name like ? limit 200", (up + "%", like)):
                    vor = t == "VOR"
                    navs.append({"kind": "DME" if vor and r[6] else t, "ident": r[0], "name": r[1] or "",
                                 "freq": f"{r[2] / 1000:.2f}" if vor else f"{r[2] / 100:.1f}".rstrip("0").rstrip("."),
                                 "unit": "MHz" if vor else "kHz", "region": r[3] or "",
                                 "country": country_for_ident(r[3] or ""), "lat": r[4], "lon": r[5]})
            atc = [{"name": r[0], "type": r[1], "freq": _vhf(r[2]), "fir": (r[3] or "")[:4],
                    "country": country_for_ident((r[3] or "")[:2])}
                   for r in con.execute("""select com_name, com_type, com_frequency, min(name) from boundary
                                           where type='C' and com_frequency > 0 and (com_name like ? or name like ?)
                                           group by com_name, com_frequency order by com_name limit ?""",
                                        (like, up + "%", limit))]
        finally:
            con.close()
        return {"airports": airports, "navaids": navs, "atc": atc}

    def locate(self, ident: str) -> list[dict]:
        con = self._con()
        if con is None:
            return []
        try:
            for sql, kind in (("select laty, lonx, name from airport where ident=?", "airport"),
                              ("select laty, lonx, name from vor where ident=?", "VOR"),
                              ("select laty, lonx, name from ndb where ident=?", "NDB"),
                              ("select laty, lonx, name from waypoint where ident=?", "waypoint")):
                rows = con.execute(sql, (self._ident(ident),)).fetchall()
                if rows:
                    return [{"lat": r[0], "lon": r[1], "kind": kind, "name": r[2] or ""} for r in rows]
        finally:
            con.close()
        return []

    def vors(self, lat=None, lon=None, radius_nm=180, ident=None) -> list[dict]:
        con = self._con()
        if con is None:
            return []
        sql = "select ident, name, laty, lonx, frequency, mag_var, dme_only from vor where "
        try:
            if ident:
                rows = con.execute(sql + "ident=?", (ident,)).fetchall()
            else:
                s, w, n, e = bbox_around(lat, lon, radius_nm)
                rows = con.execute(sql + "laty between ? and ? and lonx between ? and ?", (s, n, w, e)).fetchall()
        finally:
            con.close()
        return [{"id": r[0], "name": r[1] or "", "lat": r[2], "lon": r[3], "freq": f"{r[4] / 1000:.2f}",
                 "magvar": r[5], "dme_only": bool(r[6])} for r in rows]

    # ---- map ----------------------------------------------------------------------------------
    def map_features(self, s, w, n, e, z, layers) -> dict | None:
        con = self._con()
        if con is None:
            return None
        out: dict = {}
        box = (w, e, s, n)
        try:
            if "apt" in layers:
                cond = ("num_runway_hard > 0 and longest_runway_length >= 8000" if z <= 6 else
                        "num_runway_hard > 0 and longest_runway_length >= 5000" if z == 7 else
                        "num_runway_hard > 0" if z == 8 else "1")
                out["apt"] = [{"id": self.reverse.get(r[0], r[0]), "name": r[1], "lat": r[2], "lon": r[3], "rwy": r[4],
                               "hard": r[5] > 0, "elev": round(r[6] or 0), "twr": _vhf(r[7]), "atis": _vhf(r[8])}
                              for r in con.execute(f"""select ident, name, laty, lonx, longest_runway_length, num_runway_hard,
                                                      altitude, tower_frequency, atis_frequency from airport
                                                      where lonx between ? and ? and laty between ? and ? and {cond}
                                                      order by longest_runway_length desc
                                                      limit {150 if z <= 6 else 300}""", box)]
            if "vor" in layers and z >= 6:
                vcols = {c[1] for c in con.execute("pragma table_info(vor)")}
                dme = "dme_altitude is not null" if "dme_altitude" in vcols else "0"
                out["vor"] = [{"id": r[0], "name": r[1], "lat": r[2], "lon": r[3], "freq": f"{r[4] / 1000:.2f}",
                               "kind": _vor_kind(r[5], r[6], r[7])}
                              for r in con.execute(f"""select ident, name, laty, lonx, frequency, dme_only, type, {dme} from vor
                                                      where lonx between ? and ? and laty between ? and ? limit 400""", box)]
            if "ndb" in layers and z >= 7:
                out["ndb"] = [{"id": r[0], "name": r[1], "lat": r[2], "lon": r[3], "freq": f"{r[4] / 100:g}"}
                              for r in con.execute("""select ident, name, laty, lonx, frequency from ndb
                                                      where lonx between ? and ? and laty between ? and ? limit 400""", box)]
            if ("wpt" in layers and z >= 10) or ("vfr" in layers and z >= 8):
                kinds = (["'VFR'"] if "vfr" in layers else []) + (["'WN'", "'WU'", "'RNAV'"] if "wpt" in layers and z >= 10 else [])
                out["wpt"] = [{"id": r[0], "name": r[1] or "", "lat": r[2], "lon": r[3], "type": r[4]}
                              for r in con.execute(f"""select ident, name, laty, lonx, type from waypoint
                                                       where (artificial is null or artificial = 0) and type in ({','.join(kinds)})
                                                       and lonx between ? and ? and laty between ? and ? limit 600""", box)]
            groups = [g for g in ("atc", "ctl", "sua") if g in layers and (g == "atc" or z >= 7)]
            if groups and z >= 5:
                out.update(self._airspaces(con, s, w, n, e, z, groups))
        finally:
            con.close()
        return out

    def _airspaces(self, con, s, w, n, e, z, groups) -> dict:
        types = [t for t, g in ASP_GROUP.items() if g in groups]
        px = 360 / (256 * 2 ** z)            # degrees per pixel at this zoom
        tol, minspan = px * 1.5, px * 12     # ~1.5 px simplification; nothing smaller than ~12 px
        cap = 120 if z <= 6 else 200 if z <= 8 else 300
        asp, npts, capped = [], 0, False
        for r in con.execute(f"""select boundary_id, type, name, com_name, com_frequency, min_altitude_type, min_altitude,
                                 max_altitude_type, max_altitude, geometry
                                 from boundary where type in ({','.join('?' * len(types))})
                                 and max_lonx >= ? and min_lonx <= ? and max_laty >= ? and min_laty <= ?
                                 and (max_lonx - min_lonx > ? or max_laty - min_laty > ?)
                                 order by (type = 'C') desc, (max_lonx - min_lonx) * (max_laty - min_laty) desc
                                 limit ?""", (*types, w, e, s, n, minspan, minspan, cap)):
            try:
                poly = simplify(_polygon(r[9]), tol)
            except struct.error:
                continue
            if len(poly) < 3:
                continue
            npts += len(poly)
            if npts > 12000:                 # safety cap for old tablets (1 GB RAM)
                capped = True
                break
            asp.append({"id": r[0], "type": r[1], "group": ASP_GROUP[r[1]], "kind": ASP_TYPES.get(r[1], r[1]),
                        "name": r[2], "com": r[3] or "", "freq": _vhf(r[4]),
                        "lo": _alt(r[6], r[5]), "hi": _alt(r[8], r[7]),
                        "pts": [[round(p[1], 3), round(p[0], 3)] for p in poly]})
        out = {"asp": asp}
        if capped:
            out["capped"] = True
        return out

    PROFILE_TYPES = ("CA", "CB", "CC", "CD", "DA", "P", "R", "M", "AL", "W", "TR")   # class E-G and ATC sectors: too wide

    def route_airspaces(self, samples) -> list[dict] | None:
        if len(samples) < 2:
            return []
        con = self._con()
        if con is None:
            return None
        lats, lons = [s[0] for s in samples], [s[1] for s in samples]
        try:
            rows = con.execute(f"""select type, name, min_altitude_type, min_altitude, max_altitude_type, max_altitude,
                                          geometry, min_lonx, min_laty, max_lonx, max_laty
                                   from boundary where type in ({','.join('?' * len(self.PROFILE_TYPES))})
                                   and max_lonx >= ? and min_lonx <= ? and max_laty >= ? and min_laty <= ?""",
                               (*self.PROFILE_TYPES, min(lons), max(lons), min(lats), max(lats))).fetchall()
        finally:
            con.close()
        out = []
        for r in rows:
            inside = [r[7] <= lon <= r[9] and r[8] <= lat <= r[10] for lat, lon, _ in samples]
            if not any(inside):
                continue
            try:
                poly = _polygon(r[6])
            except struct.error:
                continue
            inside = [ok and point_in_polygon(s[1], s[0], poly) for ok, s in zip(inside, samples, strict=True)]
            lo, hi = r[3] or 0, r[5] if r[5] is not None else 100000
            start = None
            for i, ok in enumerate([*inside, False]):
                if ok and start is None:
                    start = i
                elif not ok and start is not None:
                    out.append({"name": r[1] or "", "kind": ASP_TYPES.get(r[0], r[0]), "type": r[0],
                                "group": ASP_GROUP[r[0]], "lo": _alt(r[3], r[2]), "hi": _alt(r[5], r[4]),
                                "lo_ft": round(lo), "hi_ft": round(min(hi, 100000)), "agl": r[2] == "AGL",
                                "d0": round(samples[start][2], 1), "d1": round(samples[i - 1][2], 1)})
                    start = None
        return sorted(out, key=lambda a: (a["d0"], a["lo_ft"]))

    def route_atc(self, points, cruise_ft) -> list[dict] | None:
        if len(points) < 2:
            return []
        con = self._con()
        if con is None:
            return None
        samples, tot = [(points[0][0], points[0][1], 0.0)], 0.0     # one sample every ~5 NM
        for a, b in itertools.pairwise(points):
            d = gc_nm(a, b)
            k = max(1, int(d // 5))
            for i in range(1, k + 1):
                samples.append((a[0] + (b[0] - a[0]) * i / k, a[1] + (b[1] - a[1]) * i / k, tot + d * i / k))
            tot += d
        lats, lons = [p[0] for p in points], [p[1] for p in points]
        try:
            rows = con.execute("""select com_name, com_frequency, name, min_altitude, max_altitude, geometry,
                                         min_lonx, min_laty, max_lonx, max_laty
                                  from boundary where type='C' and com_frequency > 0
                                  and max_lonx >= ? and min_lonx <= ? and max_laty >= ? and min_laty <= ?""",
                               (min(lons), max(lons), min(lats), max(lats))).fetchall()
        finally:
            con.close()
        secs = []
        for r in rows:
            lo, hi = r[3] or 0, r[4] or 10 ** 6
            if cruise_ft and not (lo <= cruise_ft <= hi):
                continue
            try:
                secs.append((r, _polygon(r[5])))
            except struct.error:
                continue
        out, cur = [], set()
        for lat, lon, dist in samples:
            here = set()
            for r, poly in secs:
                if r[6] <= lon <= r[8] and r[7] <= lat <= r[9] and point_in_polygon(lon, lat, poly):
                    here.add((r[0], r[1], r[2][:4]))
            for key in sorted(here - cur):
                if not out or (out[-1]["name"], out[-1]["f"]) != (key[0], key[1]):
                    out.append({"name": key[0], "f": key[1], "freq": _vhf(key[1]), "fir": key[2],
                                "country": country_for_ident(key[2][:2]), "nm": round(dist)})
            cur = here
        seen, res = set(), []      # same frequency repeated (split sectors): first time only
        for x in out:
            k = (x["name"], x["f"])
            if k not in seen:
                seen.add(k)
                res.append({kk: v for kk, v in x.items() if kk != "f"})
        return res
