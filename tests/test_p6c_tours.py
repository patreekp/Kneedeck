"""P6c: several tours (migration, which tour a flight belongs to, pause / resume) and the new imports."""

import base64
import io
import json
import sqlite3
import zipfile

from conftest import PLN, make_lnm_db
from fastapi.testclient import TestClient
from test_p6a_tour import TOUR_IT, env  # noqa: F401 - the fixture is used by name

from kneedeck.app import create_app
from kneedeck.config import load_settings
from kneedeck.modules.tour.tours import Tours


def b64(name, data):
    return {"name": name, "data": base64.b64encode(data if isinstance(data, bytes) else data.encode()).decode()}


def status(c, tour=""):
    return {x["n"]: x["status"] for x in c.get("/api/tour" + (f"?tour={tour}" if tour else "")).json()["legs"]}


# ------------------------------------------------------------------------------------- migration
def test_single_tour_of_earlier_versions_is_moved(tmp_path, isolated_machine):
    d = isolated_machine / "ABarthel" / "little_navmap_db"
    d.mkdir(parents=True)
    make_lnm_db(d / "little_navmap_msfs.sqlite")
    con = sqlite3.connect(d / "little_navmap_logbook.sqlite")
    con.execute("create table logbook (logbook_id integer, departure_ident text, destination_ident text, "
                "departure_time text, distance_flown real)")
    con.execute("insert into logbook values (1, 'LIRA', 'TEST', '2026-11-01T10:00:00.000+01:00', 20)")
    con.commit()
    con.close()
    data = tmp_path / "data"
    (data / "tour").mkdir(parents=True)
    (data / "tour" / "tour.csv").write_text(TOUR_IT, encoding="utf-8")
    (data / "tour" / "decisions.json").write_text('{"7": "flown"}', encoding="utf-8")
    (data / "config.yaml").write_text("modules:\n  tour:\n    enabled: true\n    options: {name: World Tour}\n",
                                      encoding="utf-8")
    c = TestClient(create_app(load_settings(data_dir=data)))
    t = c.get("/api/tour").json()
    assert t["tour"]["id"] == "world-tour" and t["tour"]["name"] == "World Tour" and t["tour"]["active"]
    assert t["count"] == 6 and status(c)["1"] == "flown"                     # the earlier flight still counts
    assert (data / "tour.old" / "tour.csv").is_file() and not (data / "tour").exists()
    assert json.loads((data / "tours" / "world-tour" / "decisions.json").read_text()) == {"7": "flown"}
    # a second start does not move anything again
    c2 = TestClient(create_app(load_settings(data_dir=data)))
    assert [x["id"] for x in c2.get("/api/tours").json()] == ["world-tour"]


# --------------------------------------------------------------------------------- flight owner
def _meta(tours, tid, **kw):
    m = tours.metas()[tid]
    m.update(kw)
    tours._save_meta(tid, m)


def test_owner_rules(tmp_path):
    tours = Tours(tmp_path)
    a = tours.create("A", [{"n": "1", "group": "", "dep": "LIRA", "arr": "TEST", "alts": [], "notes": []}], activate=False)
    b = tours.create("B", [{"n": "1", "group": "", "dep": "LIRA", "arr": "TEST", "alts": [], "notes": []}], activate=False)
    _meta(tours, a, created="2026-06-01T00:00:00Z", since="all",
          periods=[["2026-06-01T00:00:00Z", "2026-07-01T00:00:00Z"], ["2026-08-01T00:00:00Z", None]])
    _meta(tours, b, created="2026-07-01T00:00:00Z", since=None, periods=[["2026-07-01T00:00:00Z", "2026-08-01T00:00:00Z"]],
          claims=[99])

    def owner(t, fid=1):
        return tours.owner({"id": fid, "t": t})

    assert owner("2026-05-01T10:00:00Z") == a            # before A was created: A asked for every earlier flight
    assert owner("2026-06-15T10:00:00Z") == a            # A active
    assert owner("2026-07-15T10:00:00Z") == b            # A paused, B active
    assert owner("2026-08-15T10:00:00Z") == a            # A resumed
    assert owner("2026-06-15T10:00:00Z", fid=99) == b    # claimed by B whatever the time
    tours._set_active_id(a)                              # A is the active one: pausing closes its open period
    tours.activate(None)
    assert tours.metas()[a]["periods"][-1][1] is not None and tours.active_id() is None
    assert owner("2099-01-01T00:00:00Z") is None          # no tour active then


def test_pause_and_resume_through_the_api(env):  # noqa: F811
    env.post("/api/tour/import", content=TOUR_IT.encode())                   # first tour: every earlier flight
    r = env.post("/api/tours", json={"name": "Second", "files": [b64("t.csv", TOUR_IT)], "activate": True})
    assert r.status_code == 200 and r.json()["id"] == "second"
    lst = {x["id"]: x for x in env.get("/api/tours").json()}
    assert lst["second"]["active"] and not lst["tour"]["active"]
    assert status(env)["1"] == "todo"                                         # earlier flights belong to the first tour
    assert status(env, "tour")["1"] == "flown"                                # still flown there
    m = env.app.state.tours.metas()
    assert m["tour"]["periods"][-1][1] is not None and m["second"]["periods"][-1][1] is None
    assert env.post("/api/tours/tour/activate").json() == {"active": "tour"}
    assert env.post("/api/tours/none/activate").json() == {"active": None}
    assert env.get("/api/tour").json()["exists"] is False                     # nothing active now
    assert env.post("/api/tour/import", content=TOUR_IT.encode()).status_code == 409
    assert env.put("/api/tours/second", json={"name": "Second (Asia)"}).json()["ok"]
    assert env.delete("/api/tours/second").json()["ok"]
    assert [x["id"] for x in env.get("/api/tours").json()] == ["tour"]


def test_new_tour_counting_earlier_flights_from_a_date(env):  # noqa: F811
    r = env.post("/api/tours", json={"name": "Since", "files": [b64("t.csv", TOUR_IT)], "since": "2026-11-02"}).json()
    st = status(env, r["id"])
    assert st["1"] == "todo" and st["3"] == "decide"           # 1 Nov is before; 2 Nov (left LIBP, landed elsewhere) counts
    assert env.post("/api/tours", json={"name": "x", "files": [b64("t.csv", TOUR_IT)], "since": "yesterday"}).status_code == 422


def test_tour_from_the_logbook(env):  # noqa: F811
    p = env.get("/api/tours/logbook?start=2026-11-01&end=2026-11-30").json()
    assert p == {"flights": 2, "taken": 0, "first": "2026-11-01", "last": "2026-11-02"}
    r = env.post("/api/tours/from-logbook", json={"name": "November", "start": "2026-11-01", "end": "2026-11-30"}).json()
    assert r == {"id": "november", "legs": 2, "taken": 0}
    t = env.get("/api/tour").json()
    assert [(x["dep"], x["arr"], x["status"]) for x in t["legs"]] == [("LIRA", "TEST", "flown"), ("LIBP", "XXSM", "flown")]
    # those flights now belong to it: a second tour cannot take them
    assert env.get("/api/tours/logbook?start=2026-11-01&end=2026-11-30").json()["taken"] == 2
    assert env.post("/api/tours/from-logbook", json={"name": "Again", "start": "2026-11-01", "end": "2026-11-30"}).status_code == 422


# ------------------------------------------------------------------------------------------ imports
KML = """<?xml version="1.0" encoding="UTF-8"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>My trip</name>
<Folder><name>Italy</name>
<Placemark><name>2. TEST - XXSM</name><LineString><coordinates>12.59,41.8,0 12.65,41.85,0 12.7,41.9,0</coordinates></LineString></Placemark>
<Placemark><name>1. hop</name><LineString><coordinates>12.5901,41.8001,0 12.7001,41.9001,0</coordinates></LineString></Placemark>
</Folder></Document></kml>"""


def test_kml_lines_and_points(env):  # noqa: F811
    r = env.post("/api/tours", json={"name": "KML", "files": [b64("trip.kml", KML)]}).json()
    assert r["kind"] == "kml" and r["legs"] == 2
    legs = env.get("/api/tour").json()["legs"]
    assert [(x["n"], x["dep"], x["arr"], x["group"]) for x in legs] == [("1", "TEST", "XXSM", "Italy"), ("2", "TEST", "XXSM", "Italy")]
    assert legs[1]["wpts"] == [{"id": "WP1", "lat": 41.85, "lon": 12.65}]       # ends found by name / nearest airport
    pts = KML.replace("<LineString><coordinates>12.59,41.8,0 12.65,41.85,0 12.7,41.9,0</coordinates></LineString>",
                      "<Point><coordinates>12.59,41.8,0</coordinates></Point>").replace(
        "<Placemark><name>1. hop</name><LineString><coordinates>12.5901,41.8001,0 12.7001,41.9001,0</coordinates></LineString>",
        "<Placemark><name>Small strip</name><Point><coordinates>12.7,41.9,0</coordinates></Point>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("doc.kml", pts)
    r = env.post("/api/tours", json={"name": "Points", "files": [b64("p.kmz", buf.getvalue())]}).json()
    assert r["legs"] == 1 and env.get("/api/tour").json()["legs"][0]["dep"] == "TEST"


def test_own_tour_kmz_comes_back(env):  # noqa: F811
    env.post("/api/tour/import", content=TOUR_IT.encode())
    kmz = env.get("/api/tour/export/tour.kmz").content
    r = env.post("/api/tours", json={"name": "Back", "files": [b64("tour.kmz", kmz)], "activate": False}).json()
    legs = env.get(f"/api/tour?tour={r['id']}").json()["legs"]
    assert [(x["n"], x["dep"], x["arr"], x["group"]) for x in legs] == [("6", "TEST", "XXSM", "Test")]


def test_plans_zip_and_fly(env):  # noqa: F811
    second = PLN.replace(b"<DepartureID>DTTA", b"<DepartureID>LIRA").replace(b'id="DTTA"', b'id="LIRAX"')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Tour/10 Rome back.pln", second)
        z.writestr("Tour/2 Tunis-Rome.pln", PLN)
        z.writestr("Tour/readme.txt", "hello")
    r = env.post("/api/tours", json={"name": "Plans", "files": [b64("plans.zip", buf.getvalue())]}).json()
    assert r["kind"] == "plans" and r["legs"] == 2
    legs = env.get("/api/tour").json()["legs"]
    assert (legs[0]["n"], legs[0]["dep"], legs[0]["arr"]) == ("1", "DTTA", "LIRA")     # "2 ..." before "10 ..."
    assert legs[0]["wpts"][0]["id"] == "TVR" and legs[0]["group"] == "Tour" and legs[0]["plan"] == "001 2 Tunis-Rome.pln"
    fly = env.post("/api/tour/fly/1").json()
    assert fly["source"] == "tour plan"
    assert env.post("/api/tour/fly/1").json()["id"] == fly["id"]                     # not uploaded twice
    assert env.get("/api/plan").json()["plan"]["dep"] == "DTTA"
    # several plan files at once
    r = env.post("/api/tours", json={"name": "Files", "files": [b64("a.pln", PLN), b64("b.pln", second)]}).json()
    assert r["legs"] == 2
    bad = env.post("/api/tours", json={"name": "Mixed", "files": [b64("a.pln", PLN), b64("t.csv", TOUR_IT)]})
    assert bad.status_code == 422
