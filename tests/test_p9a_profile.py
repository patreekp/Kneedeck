"""P9 vertical profile: route sampling, planned altitude, terrain providers and their cache, the API."""

import math
import sqlite3
import struct
from pathlib import Path

import pytest
from conftest import _geom, make_lnm_db
from fastapi.testclient import TestClient

from kneedeck.app import create_app
from kneedeck.config import load_settings
from kneedeck.core import profile as prof
from kneedeck.core.geo import destination, gc_nm, gc_point
from kneedeck.core.plan import plan_legs
from kneedeck.providers.base import register, unregister
from kneedeck.providers.services import Terrain
from kneedeck.providers.terrain import TerrainProvider
from kneedeck.providers.terrain.globe import COLS, GlobeTiles, lnm_globe_dir, tile_of


def _plan(alts=(0, 0, 0, 0), cruise=5000):
    w = [{"id": n, "type": "WAYPOINT", "lat": 42.0, "lon": lo, "alt": a}
         for n, lo, a in zip(("AAAA", "P1", "P2", "BBBB"), (12.0, 12.5, 13.0, 13.5), alts, strict=True)]
    w[0]["type"] = w[-1]["type"] = "AIRPORT"
    return {"dep": "AAAA", "arr": "BBBB", "cruise": cruise, "wpts": w}


def test_gc_point_is_on_the_great_circle():
    a, b = (41.8, 12.6), (36.85, 10.23)
    m = gc_point(a, b, 0.5)
    assert gc_nm(a, m) == pytest.approx(gc_nm(m, b), abs=0.01)
    assert gc_point(a, b, 0) == pytest.approx(a) and gc_point(a, b, 1) == pytest.approx(b)


PERF = {"climb_fpm": 600, "climb_kt": 60, "tas": 100}   # climb 600 ft/NM; descent: the generic 3°


def test_gradients_and_defaults():
    g = prof.gradients(PERF)
    assert g["climb"] == 600 and g["descent"] == pytest.approx(318.4, abs=0.1) and g["defaults"] == ["descent"]
    g = prof.gradients({"climb_fpm": 600, "climb_kt": 60, "descent_fpm": 500, "descent_kt": 120})
    assert g["descent"] == 250 and g["defaults"] == []
    g = prof.gradients(None)
    assert (g["climb_fpm"], g["climb_kt"]) == (500, 90) and set(g["defaults"]) == {"climb_fpm", "climb_kt", "descent"}
    assert prof.gradients({"tas": 100})["climb_kt"] == 80   # 80% of the cruise TAS


def test_build_climb_cruise_descent():
    plan = _plan()
    legs, total = plan_legs(plan, lambda *_: None)
    out = prof.build(plan, legs, 300, 600, 1000, lambda pts: [0.0] * len(pts), PERF)
    assert out["nm"] == pytest.approx(total, abs=0.1) and len(out["pts"]) <= prof.MAX_SAMPLES + 5
    assert [w["alt"] for w in out["wpts"]] == [300, 5000, 5000, 600]
    ds = [p[0] for p in out["pts"]]
    assert all(any(abs(w["d"] - d) < 0.01 for d in ds) for w in out["wpts"])
    assert out["pts"][0][2] == 300 and out["pts"][-1][2] == 600
    assert out["toc"]["d"] == pytest.approx(4700 / 600, abs=0.3) and out["toc"]["alt"] == pytest.approx(5000, abs=150)
    assert out["tod"]["d"] == pytest.approx(total - 4400 / 318.4, abs=0.3)
    four = next(p for p in out["pts"] if p[0] >= 4)                 # climbing at 600 ft/NM
    assert four[2] == pytest.approx(300 + 600 * four[0], abs=2)
    assert out["low"] == [] and out["terrain"] and out["asp"] == []
    assert len(out["ll"]) == len(out["pts"]) and out["ll"][0] == [42.0, 12.0] and out["ll"][-1] == [42.0, 13.5]


def test_build_short_flight_never_reaches_cruise():
    plan = _plan(cruise=20000)
    legs, _ = plan_legs(plan, lambda *_: None)
    out = prof.build(plan, legs, 300, 600, 1000, lambda pts: [0.0] * len(pts), PERF)
    top = max(p[2] for p in out["pts"])
    assert top < 20000 and out["toc"]["alt"] == pytest.approx(top, abs=150)


def test_build_marks_low_and_leg_maxima():
    plan = _plan()
    legs, _ = plan_legs(plan, lambda *_: None)

    def terrain(pts):   # a hill at the runway end (inside the initial climb: not a warning), ridges on the first two legs
        return [2000.0 if lon < 12.02 else 4800.0 if 12.2 < lon < 12.3 else 4500.0 if 12.6 < lon < 12.9 else 100.0
                for _, lon in pts]

    out = prof.build(plan, legs, 300, 600, 1000, terrain, PERF)
    assert len(out["low"]) == 2
    assert all(d0 >= 1000 / 600 for d0, _ in out["low"])
    assert out["low"][0][1] < legs[1]["total"] < out["low"][1][0] < legs[2]["total"]
    assert [g["max"] for g in out["legs"]] == [4800, 4500, 100]
    assert out["legs"][1]["d0"] <= out["legs"][1]["at"] <= out["legs"][1]["d1"]


def test_build_airspaces_filtered_by_altitude():
    plan = _plan()
    legs, _ = plan_legs(plan, lambda *_: None)

    def asp(samples):
        assert len(samples[0]) == 3 and samples[-1][2] == pytest.approx(legs[-1]["total"], abs=0.01)
        return [{"name": "LOW", "lo_ft": 0, "hi_ft": 2500, "d0": 1, "d1": 5},
                {"name": "HIGH", "lo_ft": 19500, "hi_ft": 66000, "d0": 0, "d1": 60}]

    out = prof.build(plan, legs, 300, 600, 1000, lambda pts: [0.0] * len(pts), PERF, asp)
    assert [a["name"] for a in out["asp"]] == ["LOW"]

    def broken(samples):
        raise RuntimeError("no db")

    assert prof.build(plan, legs, 300, 600, 1000, lambda pts: [0.0] * len(pts), PERF, broken)["asp"] == []


def test_destination():
    lat, lon = destination(42.0, 12.0, 0, 60)
    assert lat == pytest.approx(43.0, abs=0.01) and lon == pytest.approx(12.0, abs=1e-6)
    assert gc_nm((42.0, 12.0), destination(42.0, 12.0, 77, 5)) == pytest.approx(5, abs=0.01)


def test_safe_level_from_the_corridor():
    plan = _plan()
    legs, _ = plan_legs(plan, lambda *_: None)

    def hill_north(pts):   # 3240 ft 3 NM north of the track (42°N + 0.05°), 100 ft elsewhere
        return [3240.0 if lat > 42.04 else 100.0 for lat, _ in pts]

    wide = prof.build(plan, legs, 300, 600, 1000, hill_north, PERF, corridor_nm=5)
    assert [g["cmax"] for g in wide["legs"]] == [3240] * 3 and [g["safe"] for g in wide["legs"]] == [4300] * 3
    assert [g["max"] for g in wide["legs"]] == [100] * 3                    # the track itself is low
    narrow = prof.build(plan, legs, 300, 600, 1000, hill_north, PERF, corridor_nm=2)
    assert [g["safe"] for g in narrow["legs"]] == [1100] * 3 and narrow["corridor"] == 2
    assert len(prof.corridor(legs, 5)[0]) == 11 * (math.ceil(legs[1]["total"]) + 1)   # 1 NM grid, 11 across
    none = prof.build(plan, legs, 300, 600, 1000, lambda pts: [None] * len(pts), PERF)
    assert all(g["safe"] is None for g in none["legs"])


def test_build_without_terrain_or_altitudes():
    plan = _plan(cruise=0)
    legs, _ = plan_legs(plan, lambda *_: None)
    out = prof.build(plan, legs, None, None, 1000, lambda pts: [None] * len(pts))
    assert not out["terrain"] and out["low"] == [] and all(p[1] is None and p[2] is None for p in out["pts"])
    assert all(g["max"] is None for g in out["legs"])


# ---------------------------------------------------------------- GLOBE tiles
def test_tile_of():
    assert tile_of(89.99, -179.99) == ("a10g", 1, 1)
    assert tile_of(41.8, 12.6)[0] == "g10g"
    assert tile_of(-0.01, 100)[0] == "l10g" and tile_of(-60, -100)[0] == "m10g"
    assert tile_of(0, 180)[0] == "e10g"   # 180°E is 180°W


def test_globe_reads_metres_and_sea(tmp_path):
    d = tmp_path / "globe"
    d.mkdir()
    grid = [0] * (2 * COLS + 4)
    grid[COLS + 1] = 1000          # row 1, column 1
    grid[COLS + 2] = -500          # the sea
    (d / "e10g").write_bytes(struct.pack(f"<{len(grid)}h", *grid))
    settings = load_settings(data_dir=tmp_path / "data")
    g = GlobeTiles({"folder": str(d)}, settings)
    pts = [(49.99, -179.99), (49.99, -179.98), (41.8, 12.6)]
    assert g.elevations(pts) == [3281, 0.0, None]   # 1000 m; sea; a tile that is not there
    assert g.health().params["n"] == 1


def test_globe_folder_from_little_navmap(isolated_machine):
    ini = isolated_machine / "ABarthel" / "little_navmap.ini"
    ini.parent.mkdir(parents=True)
    ini.write_text("[x]\nWidget_lineEditCacheOfflineDataPath=E:\\\\Data\\\\GLOBE\\\\all10\n", encoding="utf-8")
    assert lnm_globe_dir() == Path("E:\\Data\\GLOBE\\all10")


# ---------------------------------------------------------------- the service and the API
class _Half(TerrainProvider):
    """Knows only the points east of 13°E."""
    id = "t-half"
    calls = 0

    def elevations(self, points):
        type(self).calls += 1
        return [2000.0 if lon > 13 else None for _, lon in points]


class _All(TerrainProvider):
    id = "t-all"
    calls = 0

    def elevations(self, points):
        type(self).calls += 1
        return [500.0] * len(points)


@pytest.fixture
def fakes():
    for c in (_Half, _All):
        c.calls = 0
        register(c)
    yield
    unregister("terrain", "t-half")
    unregister("terrain", "t-all")


def test_terrain_chain_and_cache(tmp_path, fakes):
    from kneedeck.providers.manager import ProviderManager
    settings = load_settings(data_dir=tmp_path / "data")
    pm = ProviderManager(settings)
    pm.set_entries("terrain", [{"id": "t-half", "enabled": True}, {"id": "t-all", "enabled": True},
                               {"id": "globe", "enabled": False}, {"id": "openmeteo", "enabled": False}])
    ter = Terrain(settings, pm)
    pts = [(42.0, 12.5), (42.0, 13.5)]
    assert ter.elevations(pts) == [500.0, 2000.0]
    assert ter.elevations(pts) == [500.0, 2000.0] and _Half.calls == 1 and _All.calls == 1   # second time: the cache


def test_profile_api(tmp_path, fakes):
    db = make_lnm_db(tmp_path / "lnm.sqlite")
    con = sqlite3.connect(db)   # a class D zone around TEST and an ATC sector (left out of the profile)
    ctr = [(12.5, 41.75), (12.75, 41.75), (12.75, 41.95), (12.5, 41.95)]
    con.execute("insert into boundary values (2, 'CD', 'TEST CTR', null, null, null, 'AGL', 0, 'MSL', 2500, ?, "
                "12.5, 41.75, 12.75, 41.95)", (_geom(ctr),))
    con.commit()
    con.close()
    c = TestClient(create_app(load_settings(data_dir=tmp_path / "data")))
    c.put("/api/config/providers/navdata", json=[{"id": "lnm", "enabled": True, "options": {"db_path": str(db)}},
                                                 {"id": "ourairports", "enabled": False}])
    c.put("/api/config/providers/terrain", json=[{"id": "t-all", "enabled": True}, {"id": "globe", "enabled": False},
                                                 {"id": "openmeteo", "enabled": False}])
    assert c.get("/api/profile").status_code == 404
    assert c.post("/api/plans/manual", json={"dep": "TEST", "arr": "XXSM", "route": "TN", "cruise": 3000}).status_code == 200
    r = c.get("/api/profile").json()
    assert r["terrain"] and r["margin"] == 1000 and r["key"].startswith("TEST-XXSM-")
    alts = [w["alt"] for w in r["wpts"]]
    assert alts[0] == 427 and alts[-1] == 100 and 427 < alts[1] < 3000   # airport elevations; a short hop
    assert r["perf"]["defaults"] and r["low"]   # never 1000 ft above the 500 ft terrain on such a short hop
    assert [a["name"] for a in r["asp"]] == ["TEST CTR"] and r["asp"][0]["d0"] == 0 and r["asp"][0]["lo"] == "GND"
    r = c.get("/api/profile?climb_fpm=1000&climb_kt=60&descent_fpm=1000&descent_kt=60").json()
    assert r["perf"]["defaults"] == [] and r["perf"]["climb"] == 1000
    c.put("/api/config/general", json={"terrain_margin": 500})
    assert c.get("/api/profile").json()["margin"] == 500
