import io
import zipfile

import pytest
from test_p6a_tour import TOUR_IT, env  # noqa: F401 - the fixture is used by name

from kneedeck.modules.logbook import recorder as rec_mod
from kneedeck.modules.logbook.recorder import Recorder

APTS = {"TEST": (41.80, 12.59), "XXSM": (41.90, 12.70)}


def nearest(lat, lon):
    code = min(APTS, key=lambda k: abs(APTS[k][0] - lat) + abs(APTS[k][1] - lon))
    return {"icao": code, "name": code.title(), "lat": APTS[code][0], "lon": APTS[code][1]}


def flight(t0=1_800_000_000.0, dep=(41.80, 12.59), arr=(41.90, 12.70), src="PC"):
    """Live states of a short flight, one every 10 s: taxi, takeoff, cruise, landing, taxi in, parked."""
    seq = [(dep, True, 0)] * 2 + [(dep, True, 15)] * 3 + [(dep, False, 90)] * 2
    seq += [((dep[0] + (arr[0] - dep[0]) * k / 10, dep[1] + (arr[1] - dep[1]) * k / 10), False, 120) for k in range(1, 10)]
    seq += [(arr, True, 60), (arr, True, 15)] + [(arr, True, 0)] * 8
    return [{"lat": p[0], "lon": p[1], "on_ground": g, "gs": gs, "alt": 0 if g else 3000, "t": t0 + 10 * i, "src": src,
             "aircraft": "C172"} for i, (p, g, gs) in enumerate(seq)]


def test_records_a_flight(tmp_path):
    r = Recorder(tmp_path, nearest)
    saved = [x for st in flight() if (x := r.feed(st))]
    assert len(saved) == 1
    f = saved[0]
    assert (f["id"], f["dep"], f["arr"], f["aircraft"], f["landings"], f["incomplete"]) == (1, "TEST", "XXSM", "C172", 1, False)
    assert f["takeoff"] < f["landing"] < f["block_on"] and f["block_off"] < f["takeoff"]
    assert 6 < f["nm"] < 9                                   # ~7.7 nm TEST -> XXSM, ground roll not counted
    assert r.flights() == [f] and len(r.track_of(1)) == f["points"] > 10
    assert r.phase == "parked"


def test_taxi_and_back_is_not_a_flight(tmp_path):
    r = Recorder(tmp_path, nearest)
    t0 = 1_800_000_000.0
    sts = [{"lat": 41.8, "lon": 12.59, "on_ground": True, "gs": 15, "t": t0 + i} for i in range(5)]
    sts += [{"lat": 41.8, "lon": 12.59, "on_ground": True, "gs": 0, "t": t0 + 10 + i * 30} for i in range(12)]
    assert not any(r.feed(st) for st in sts) and r.flights() == [] and r.phase == "parked"


def test_replays_are_not_recorded(tmp_path):
    r = Recorder(tmp_path, nearest)
    assert not any(r.feed(st) for st in flight(src="replay")) and r.phase == "parked"


def test_touch_and_go_and_sim_closed_in_the_air(tmp_path):
    r = Recorder(tmp_path, nearest)
    sts = flight()
    landing = next(i for i, s in enumerate(sts) if i > 10 and s["on_ground"])
    tg = sts[:landing + 1] + [dict(s, t=s["t"] + 20) for s in sts[5:landing + 1]]   # down, up again, fly, land
    tg = [dict(s, t=1_800_000_000.0 + 10 * i) for i, s in enumerate(tg)] + \
         [dict(sts[-1], t=1_800_000_000.0 + 10 * (len(tg) + i)) for i in range(8)]
    saved = [x for st in tg if (x := r.feed(st))]
    assert len(saved) == 1 and saved[0]["landings"] == 2
    for st in flight(t0=1_900_000_000.0)[:12]:              # second flight: the sim closes in the air
        r.feed(st)
    assert r.phase == "airborne"
    f = r.tick(now=1_900_000_000.0 + 12 * 10 + rec_mod.LOST_S + 1)
    assert f["incomplete"] and f["arr"] == "" and f["id"] == 2


def test_live_flight_marks_the_tour_leg(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(rec_mod, "STOP_S", 0)                 # the test pushes in real time: no 60 s wait
    env.put("/api/config/modules/live", json={"enabled": True})
    env.put("/api/config/modules/logbook", json={"enabled": True})
    env.post("/api/tour/import", content=TOUR_IT.encode())
    assert env.get("/api/logbook").json()["flights"] == []
    for st in flight():
        assert env.post("/api/live", json={k: v for k, v in st.items() if k != "t"}).status_code == 200
    lb = env.get("/api/logbook").json()
    assert len(lb["flights"]) == 1 and lb["flights"][0]["dep"] == "TEST" and lb["flights"][0]["arr"] == "XXSM"
    assert lb["recording"]["phase"] == "parked"

    def status():
        return {x["n"]: x["status"] for x in env.get("/api/tour").json()["legs"]}
    assert status()["6"] == "todo"                            # leg 6 TEST -> XXSM: progress still from LNM
    env.put("/api/config/modules/tour/options", json={"progress": "both"})
    assert status()["6"] == "flown"
    env.put("/api/config/modules/tour/options", json={"progress": "kneedeck"})
    st = status()
    assert st["6"] == "flown" and st["1"] == "todo"           # LNM's flight LIRA -> TEST no longer counted

    kml = zipfile.ZipFile(io.BytesIO(env.get("/api/tour/export/logbook.kmz").content)).read("doc.kml").decode()
    assert "6. Test Field (TEST) to Small Strip (XXSM)" in kml and "<gx:Track>" in kml
    csv_ = env.get("/api/tour/export/logbook.csv").text
    assert "Kneedeck logbook" in csv_

    show = env.get("/api/tour/leg/6/show").json()          # "View on the map": waypoints + the flown track
    assert show["title"] == "6. TEST → XXSM" and [w["id"] for w in show["wpts"]][::len(show["wpts"]) - 1] == ["TEST", "XXSM"]
    assert len(show["tracks"]) == 1 and len(show["tracks"][0]["pts"]) >= 3 and show["tracks"][0]["src"] == "kd"
    env.put("/api/config/modules/tour/options", json={"progress": "lnm"})   # the map shows both logbooks anyway
    assert [x["src"] for x in env.get("/api/tour/leg/6/show").json()["tracks"]] == ["kd"]
    env.put("/api/config/modules/tour/options", json={"progress": "kneedeck"})
    assert env.get("/api/tour/leg/2/show").json()["tracks"] == []
    assert env.get("/api/tour/leg/999/show").status_code == 404

    fid = lb["flights"][0]["id"]
    assert len(env.get(f"/api/logbook/{fid}").json()["track"]) >= 3     # real-time pushes: one point per 5 s + phase changes
    assert env.delete(f"/api/logbook/{fid}").status_code == 200
    assert env.get("/api/logbook").json()["flights"] == [] and status()["6"] == "todo"


def test_module_off(env):  # noqa: F811
    assert env.get("/api/logbook").status_code == 404


@pytest.fixture(autouse=True)
def _no_tick_thread():
    """TestClient without `with` never starts the lifespan: nothing to stop."""
    yield
