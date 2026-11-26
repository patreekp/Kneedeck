import os
import time

import pytest
from conftest import LNMPLN, PLN, make_lnm_db
from fastapi.testclient import TestClient

from kneedeck.app import create_app
from kneedeck.config import load_settings
from kneedeck.core.plan import PlanError, parse_plan, parse_world_position


# ---------------------------------------------------------------- parsers
def test_parse_lnmpln():
    p = parse_plan("x.lnmpln", LNMPLN)
    assert (p["dep"], p["arr"], p["type"], p["cruise"], p["aircraft"]) == ("LIRA", "DTTA", "VFR", 5000, "Test TBM")
    assert p["alternates"] == ["LIXX"] and [w["id"] for w in p["wpts"]] == ["LIRA", "ABETO", "DTTA"]
    assert p["title"] == "LIRA → DTTA"


def test_parse_pln_with_bom():
    p = parse_plan("x.PLN", PLN)
    assert (p["dep"], p["arr"], p["type"], p["cruise"]) == ("DTTA", "LIRA", "IFR", 9000)
    assert p["wpts"][1]["type"] == "VOR"
    assert p["wpts"][0]["lat"] == pytest.approx(36.851, abs=1e-3) and p["wpts"][0]["lon"] == pytest.approx(10.2272, abs=1e-3)


def test_world_position_hemispheres():
    lat, lon, alt = parse_world_position("S33° 56' 46.00\",W18° 36' 6.00\",+000151.00")
    assert lat == pytest.approx(-33.946, abs=1e-3) and lon == pytest.approx(-18.6017, abs=1e-3) and alt == 151


@pytest.mark.parametrize("name,data", [("x.txt", b"x"), ("x.pln", b"<nope"), ("x.lnmpln", b"<a/>"),
                                       ("x.lnmpln", LNMPLN.replace(b"<Waypoint>", b"<Skip>", 2))])
def test_parse_errors(name, data):
    with pytest.raises(PlanError):
        parse_plan(name, data)


# ---------------------------------------------------------------- service and API
@pytest.fixture
def env(tmp_path):
    """Navdata from a tiny LNM db (alias LIRA=TEST) + one plan folder with two plans."""
    folder = tmp_path / "plans"
    (folder / "sub").mkdir(parents=True)
    (folder / "old.pln").write_bytes(PLN)
    os.utime(folder / "old.pln", (time.time() - 3600, time.time() - 3600))
    (folder / "sub" / "new.lnmpln").write_bytes(LNMPLN)
    (folder / "broken.lnmpln").write_bytes(b"<garbage")
    db = make_lnm_db(tmp_path / "lnm.sqlite")
    c = TestClient(create_app(load_settings(data_dir=tmp_path / "data")))
    c.put("/api/config/providers/navdata", json=[
        {"id": "lnm", "enabled": True, "options": {"db_path": str(db), "aliases": "LIRA=TEST"}},
        {"id": "ourairports", "enabled": False}])
    c.put("/api/config/providers/plans", json=[
        {"id": "folders", "enabled": True, "options": {"folders": str(folder), "recursive": True}},
        {"id": "local", "enabled": True}])
    return c


def test_list_newest_first_and_broken_skipped(env):
    plans = env.get("/api/plans").json()
    assert [p["file"] for p in plans] == ["new.lnmpln", "old.pln"]
    assert plans[0]["id"] == "folders:0/sub/new.lnmpln" and plans[0]["title"] == "LIRA → DTTA"
    assert env.get("/api/plans/" + plans[1]["id"]).json()["dep"] == "DTTA"
    assert env.get("/api/plans/folders:0/../../etc").status_code == 404     # no escaping the folder


def test_pln_hidden_next_to_lnmpln(env, tmp_path):
    (tmp_path / "plans" / "sub" / "new.pln").write_bytes(PLN)       # LNM's export of the same plan
    (tmp_path / "plans" / "sub" / "alone.pln").write_bytes(PLN)
    files = [p["file"] for p in env.get("/api/plans").json()]
    assert "new.pln" not in files and "alone.pln" in files and "new.lnmpln" in files
    assert env.get("/api/plans/folders:0/sub/new.pln").status_code == 200   # still readable by id


def test_auto_mode_follows_newest_and_full_plan(env, tmp_path):
    full = env.get("/api/plan").json()
    assert full["mode"] == "auto" and full["id"] == "folders:0/sub/new.lnmpln"
    plan = full["plan"]
    assert plan["wpts"][0]["dist"] == 0 and plan["wpts"][1]["crs"] is not None
    assert plan["nm"] == pytest.approx(plan["wpts"][-1]["total"])
    assert full["apts"]["dep"]["ident"] == "TEST" and full["apts"]["dep"]["charts"] == []
    assert full["apts"]["arr"] == {"icao": "DTTA", "missing": True, "charts": []}   # DTTA not in the tiny db
    assert "alt1" in full["apts"]
    assert full["atc"] and full["atc"][0]["name"] == "ROMA CONTROL"

    # a newer file appears: auto mode switches to it
    newer = tmp_path / "plans" / "newer.pln"
    newer.write_bytes(PLN)
    os.utime(newer, (time.time() + 60, time.time() + 60))
    assert env.get("/api/plan").json()["id"] == "folders:0/newer.pln"


def test_fixed_mode_keeps_copy(env, tmp_path):
    assert env.put("/api/plan/active", json={"id": "folders:0/old.pln"}).json() == {"mode": "fixed", "id": "folders:0/old.pln"}
    assert env.get("/api/plan").json()["plan"]["dep"] == "DTTA"
    (tmp_path / "plans" / "old.pln").unlink()
    full = env.get("/api/plan").json()
    assert full["mode"] == "fixed" and full["plan"]["dep"] == "DTTA"            # file gone, copy kept
    assert env.put("/api/plan/active", json={"id": "folders:0/nope.pln"}).status_code == 404
    assert env.put("/api/plan/active", json={}).json()["mode"] == "auto"


def test_upload(env):
    r = env.post("/api/plans/upload?name=../../evil name.pln", content=PLN)
    assert r.status_code == 200
    pid = r.json()["id"]
    assert pid.startswith("local:") and "/" not in pid[6:] and ".." not in pid
    assert env.get("/api/plan").json()["id"] == pid                             # activated
    assert env.post("/api/plans/upload?name=x.pln", content=b"<bad").status_code == 422
    assert env.post("/api/plans/upload?name=x.exe", content=PLN).status_code == 422


def test_manual_plan(env):
    r = env.post("/api/plans/manual", json={"dep": "lira", "arr": "LIRA", "route": "TVR tn", "cruise": 4500})
    assert r.status_code == 200, r.text
    plan = env.get("/api/plan").json()["plan"]
    assert [w["id"] for w in plan["wpts"]] == ["LIRA", "TVR", "TN", "LIRA"] and plan["cruise"] == 4500
    bad = env.post("/api/plans/manual", json={"dep": "LIRA", "arr": "ZZZZ", "route": "NOPE"})
    assert bad.status_code == 422 and "NOPE" in bad.text and "ZZZZ" in bad.text


def test_delete_only_local_and_pin(env):
    pid = env.post("/api/plans/upload?name=a.pln", content=PLN).json()["id"]
    assert env.delete("/api/plans/folders:0/old.pln").status_code == 409
    env.put("/api/config/pin", json={"new": "1234"})
    assert env.delete("/api/plans/" + pid).status_code == 401
    assert env.delete("/api/plans/" + pid, headers={"X-Kneedeck-Pin": "1234"}).status_code == 200
    assert env.get("/api/plans/" + pid).status_code == 404


def test_no_plan_anywhere(tmp_path):
    c = TestClient(create_app(load_settings(data_dir=tmp_path)))
    assert c.get("/api/plan").json() == {"mode": "auto", "id": None, "plan": None}
    folders = next(p for p in c.get("/api/config").json()["providers"]["plans"] if p["id"] == "folders")
    assert folders["enabled"] is False          # no "Little Navmap Files" folder on this (isolated) machine
