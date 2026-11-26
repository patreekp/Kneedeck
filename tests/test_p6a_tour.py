import sqlite3

import pytest
from conftest import make_lnm_db
from fastapi.testclient import TestClient

from kneedeck.app import create_app
from kneedeck.config import load_settings
from kneedeck.modules.tour.core import TourError, parse_csv

TOUR_IT = ("\ufeffnumero;continente;partenza;arrivo;alternato_1;alternato_2;note\n"
           "1;Europe;LIRA;TEST;;;\n2;Europe;TEST;LIBP;;;volata, non registrata\n3;Africa;LIBP;DTTA;DTTI;;\n"
           "4;Africa;DTTA;DTTF;;;\n5;Africa;DTTF;DAAG;;;\n6;Test;TEST;XXSM;;;\n")


def test_parse_english_comma_csv():
    legs = parse_csv("dep,arr,alt1\nlira,lirf,liru\nLIRF,LIBP,\n")
    assert [(x["n"], x["dep"], x["arr"], x["alts"]) for x in legs] == [("1", "LIRA", "LIRF", ["LIRU"]), ("2", "LIRF", "LIBP", [])]
    with pytest.raises(TourError):
        parse_csv("a,b\n1,2\n")


@pytest.fixture
def env(tmp_path, isolated_machine):
    d = isolated_machine / "ABarthel" / "little_navmap_db"
    d.mkdir(parents=True)
    make_lnm_db(d / "little_navmap_msfs.sqlite")
    con = sqlite3.connect(d / "little_navmap_logbook.sqlite")
    con.execute("create table logbook (logbook_id integer, departure_ident text, destination_ident text, "
                "departure_time text, distance_flown real, departure_name text, destination_name text, aircraft_name text, "
                "aircraft_registration text, flightplan blob, aircraft_trail blob)")
    con.executemany("insert into logbook (logbook_id, departure_ident, destination_ident, departure_time, distance_flown) "
                    "values (?,?,?,?,?)", [
        (1, "LIRA", "TEST", "2026-11-01T10:00", 20),     # leg 1 flown
        (2, "LIBP", "XXSM", "2026-11-02T10:00", 50),     # leg 3: left LIBP, landed elsewhere -> decide
    ])
    con.commit()
    con.close()
    c = TestClient(create_app(load_settings(data_dir=tmp_path / "data")))
    assert c.get("/api/tour").status_code == 404                     # module off by default
    c.put("/api/config/modules/tour", json={"enabled": True})
    return c


def test_import_and_progress(env):
    assert env.get("/api/tour").json()["exists"] is False
    assert env.post("/api/tour/import", content=TOUR_IT.encode()).json()["legs"] == 6
    t = env.get("/api/tour").json()
    st = {x["n"]: x["status"] for x in t["legs"]}
    assert st == {"1": "flown", "2": "flown", "3": "decide", "4": "todo", "5": "todo", "6": "todo"}
    assert t["flown"] == 2 and t["next"] == "3" and t["logbook"] is True
    assert t["legs"][0]["arr_name"] == "Test Field"


def test_decisions(env):
    env.post("/api/tour/import", content=TOUR_IT.encode())
    env.put("/api/tour/decision/2", json={"choice": "repeat"})
    assert {x["n"]: x["status"] for x in env.get("/api/tour").json()["legs"]}["3"] == "repeat"
    env.put("/api/tour/decision/2", json={"choice": "flown"})
    t = env.get("/api/tour").json()
    assert t["legs"][2]["status"] == "flown" and t["next"] == "4"
    env.put("/api/tour/decision/2", json={"choice": None})
    assert env.get("/api/tour").json()["legs"][2]["status"] == "decide"


def test_fly_a_leg_makes_it_the_active_plan(env):
    env.post("/api/tour/import", content=TOUR_IT.encode())
    r = env.post("/api/tour/fly/6").json()
    assert r["source"] == "direct"
    plan = env.get("/api/plan").json()
    assert plan["mode"] == "fixed" and (plan["plan"]["dep"], plan["plan"]["arr"]) == ("TEST", "XXSM")
    assert env.post("/api/tour/fly/1").status_code == 422          # LIRA unknown to the data sources: said clearly
    assert env.post("/api/tour/fly/99").status_code == 404


def test_bad_import(env):
    assert env.post("/api/tour/import", content=b"hello;world\n1;2\n").status_code == 422


def test_exports(env):
    env.post("/api/tour/import", content=TOUR_IT.encode())
    csv_ = env.get("/api/tour/export/logbook.csv")
    assert csv_.status_code == 200 and csv_.text.splitlines()[0].startswith("Aircraft Name,Aircraft Type")
    assert len(csv_.text.splitlines()) == 3                        # header + 2 flights
    import io
    import zipfile
    for kind in ("logbook.kmz", "tour.kmz"):
        r = env.get(f"/api/tour/export/{kind}")
        assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
        kml = zipfile.ZipFile(io.BytesIO(r.content)).read("doc.kml").decode()
        assert kml.startswith("<?xml") and "<Document>" in kml
    assert "<Folder><name>Test</name>" in zipfile.ZipFile(io.BytesIO(env.get("/api/tour/export/tour.kmz").content)).read("doc.kml").decode()
    assert env.get("/api/tour/export/nope").status_code == 404
