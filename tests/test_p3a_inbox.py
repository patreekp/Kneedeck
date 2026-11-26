import sqlite3

import pytest
from conftest import LNMPLN, PLN, make_lnm_db
from fastapi.testclient import TestClient

from kneedeck.app import create_app
from kneedeck.config import load_settings
from kneedeck.inbox import InboxError, check_name


def _client(data):
    return TestClient(create_app(load_settings(data_dir=data)))


def _logbook(path):
    con = sqlite3.connect(path)
    con.execute("create table logbook (logbook_id integer, departure_ident text)")
    con.commit()
    con.close()
    return path


@pytest.mark.parametrize("name", ["little_navmap_msfs.sqlite", "little_navmap_logbook.sqlite", "plans/VFR A (B) to C.lnmpln",
                                  "plans/x.PLN"])
def test_names_accepted(name):
    assert check_name(name) == name


@pytest.mark.parametrize("name", ["../x.sqlite", "little_navmap_userdata.sqlite", "plans/../../evil.pln", "plans/a/b.pln",
                                  "/etc/passwd", "x.exe", "plans/x.txt"])
def test_names_refused(name):
    with pytest.raises(InboxError):
        check_name(name)


def test_upload_lnm_db_switches_the_provider_on(tmp_path):
    c = _client(tmp_path / "data")
    lnm = next(p for p in c.get("/api/config").json()["providers"]["navdata"] if p["id"] == "lnm")
    assert lnm["enabled"] is False                                  # nothing on this (isolated) machine
    db = make_lnm_db(tmp_path / "x.sqlite").read_bytes()
    r = c.put("/api/sync/file?name=little_navmap_msfs.sqlite&mtime=1700000000", content=db)
    assert r.status_code == 200, r.text
    assert r.json()["size"] == len(db) and r.json()["mtime"] == 1700000000
    lnm = next(p for p in c.get("/api/config").json()["providers"]["navdata"] if p["id"] == "lnm")
    assert lnm["enabled"] is True and lnm["health"]["status"] == "ok"
    assert c.get("/api/apt/TEST").json()["source"] == "lnm"         # data from the uploaded database


def test_invalid_files_are_refused_and_old_one_kept(tmp_path):
    c = _client(tmp_path / "data")
    good = make_lnm_db(tmp_path / "x.sqlite").read_bytes()
    assert c.put("/api/sync/file?name=little_navmap_msfs.sqlite", content=good).status_code == 200
    assert c.put("/api/sync/file?name=little_navmap_msfs.sqlite", content=b"garbage" * 100).status_code == 422
    logbook = _logbook(tmp_path / "lb.sqlite").read_bytes()
    assert c.put("/api/sync/file?name=little_navmap_msfs.sqlite", content=logbook).status_code == 422   # wrong kind
    assert (tmp_path / "data" / "sync" / "little_navmap_msfs.sqlite").read_bytes() == good
    assert c.put("/api/sync/file?name=little_navmap_logbook.sqlite", content=logbook).status_code == 200
    assert c.put("/api/sync/file?name=plans/bad.pln", content=b"<nope").status_code == 422
    assert c.put("/api/sync/file?name=../../x.pln", content=PLN).status_code == 422
    assert not list((tmp_path / "data" / "sync" / ".incoming").glob("*"))       # no leftovers


def test_plans_from_the_agent_are_listed(tmp_path):
    c = _client(tmp_path / "data")
    assert c.put("/api/sync/file?name=plans/LIRA to DTTA.lnmpln", content=LNMPLN).status_code == 200
    folders = next(p for p in c.get("/api/config").json()["providers"]["plans"] if p["id"] == "folders")
    assert folders["enabled"] is True
    assert c.get("/api/plan").json()["plan"]["title"] == "LIRA → DTTA"


def test_status_request_and_heartbeat(tmp_path):
    c = _client(tmp_path / "data")
    c.put("/api/sync/file?name=plans/a.pln", content=PLN)
    st = c.get("/api/sync").json()
    assert [f["name"] for f in st["files"]] == ["plans/a.pln"] and st["agent"] is None and not st["requested"]
    assert c.post("/api/sync/request").json() == {"requested": True}
    hb = c.post("/api/sync/agent", json={"host": "SIMPC", "version": "0.0.1"}).json()
    assert hb["sync_now"] is True and "plans/a.pln" in hb["have"]
    assert c.post("/api/sync/agent", json={"host": "SIMPC"}).json()["sync_now"] is False   # cleared
    assert c.get("/api/sync").json()["agent"]["host"] == "SIMPC"
    assert c.request("DELETE", "/api/sync/file?name=plans/a.pln").status_code == 200
    assert c.get("/api/sync").json()["files"] == []


def test_sync_writes_need_the_pin(tmp_path):
    c = _client(tmp_path / "data")
    c.put("/api/config/pin", json={"new": "1234"})
    assert c.put("/api/sync/file?name=plans/a.pln", content=PLN).status_code == 401
    assert c.post("/api/sync/agent", json={}).status_code == 401
    assert c.put("/api/sync/file?name=plans/a.pln", content=PLN, headers={"X-Kneedeck-Pin": "1234"}).status_code == 200
    assert c.get("/api/sync").status_code == 200                                 # reading stays open
