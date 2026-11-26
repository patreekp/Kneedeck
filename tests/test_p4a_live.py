import gzip
import json
import shutil
import sqlite3
import subprocess
import time
from pathlib import Path

import pytest
from conftest import make_lnm_db
from fastapi.testclient import TestClient

from kneedeck.app import create_app
from kneedeck.config import load_settings
from kneedeck.modules.live.hub import LiveError, LiveHub, normalize
from kneedeck.modules.live.replay import track

WEB = Path(__file__).resolve().parents[1] / "kneedeck" / "web"


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_client_scripts_parse():
    """Every client script must at least parse (a broken string once took the config page down)."""
    for js in sorted(WEB.glob("*/*.js")):
        if "vendor" in js.parts:
            continue
        r = subprocess.run(["node", "--check", str(js)], capture_output=True, text=True)
        assert r.returncode == 0, f"{js.name}: {r.stderr}"


def gpx(points):
    pts = "".join(f'<trkpt lat="{la}" lon="{lo}"><ele>{e}</ele><time>2026-11-20T10:{m:02d}:00Z</time></trkpt>'
                  for m, (la, lo, e) in enumerate(points))
    return gzip.compress(f'<gpx xmlns="http://www.topografix.com/GPX/1/1"><trk><trkseg>{pts}</trkseg></trk></gpx>'.encode())


@pytest.fixture
def env(tmp_path, isolated_machine):
    d = isolated_machine / "ABarthel" / "little_navmap_db"
    d.mkdir(parents=True)
    make_lnm_db(d / "little_navmap_msfs.sqlite")
    con = sqlite3.connect(d / "little_navmap_logbook.sqlite")
    con.execute("create table logbook (logbook_id integer, departure_ident text, destination_ident text, departure_time text, "
                "aircraft_name text, aircraft_trail blob)")
    # one point a minute: on the ground, climbing north, ~144 kt, then a point 2 nm east
    trail = gpx([(41.80, 12.59, 100), (41.80, 12.59, 100), (41.84, 12.59, 400), (41.88, 12.59, 900), (41.88, 12.6347, 900)])
    con.executemany("insert into logbook values (?,?,?,?,?,?)", [
        (1, "TEST", "XXSM", "2026-11-20T10:00", "C172", trail),
        (2, "XXSM", "TEST", "2026-11-21T10:00", "C172", None),     # no track: not offered for replay
    ])
    con.commit()
    con.close()
    c = TestClient(create_app(load_settings(data_dir=tmp_path / "data")))
    assert c.get("/api/live").status_code == 404                     # module off by default
    assert c.put("/api/config/modules/live", json={"enabled": True}).status_code == 200
    c.logbook = d / "little_navmap_logbook.sqlite"
    return c


def test_normalize():
    st = normalize({"lat": "41.8", "lon": 12.5, "hdg": 370, "gs": 98.4, "extra": "dropped"})
    assert st == {"lat": 41.8, "lon": 12.5, "hdg": 10.0, "gs": 98.4, "on_ground": False}
    for bad in ({"lat": 41}, {"lat": 95, "lon": 0}, {"lat": "x", "lon": 0}, {"lat": float("nan"), "lon": 0}):
        with pytest.raises(LiveError):
            normalize(bad)


def test_hub_stale_and_wait(monkeypatch):
    hub = LiveHub()
    v = hub.version
    hub.publish({"lat": 1, "lon": 2}, "pc")
    assert hub.wait(v, 0.01) == v + 1 and hub.state()["src"] == "pc"
    monkeypatch.setattr(time, "time", lambda: hub._state["t"] + 11)
    assert hub.state() is None


def test_push_and_read(env):
    r = env.post("/api/live", json={"lat": 41.8, "lon": 12.59, "alt": 3500, "hdg": 270, "gs": 105, "src": "SIM-PC"})
    assert r.status_code == 200
    st = env.get("/api/live").json()["state"]
    assert (st["src"], st["alt"], st["hdg"], st["on_ground"]) == ("SIM-PC", 3500, 270, False)
    assert env.post("/api/live", json={"lat": 100, "lon": 0}).status_code == 422


def test_stream(env):
    env.post("/api/live", json={"lat": 41.8, "lon": 12.59, "src": "SIM-PC"})
    with env.stream("GET", "/api/live/stream?limit=1") as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        body = "".join(r.iter_text())
    data = [json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: ")]
    assert body.startswith("retry: 3000") and data[0]["src"] == "SIM-PC"


def test_push_needs_the_pin(env):
    env.put("/api/config/pin", json={"new": "1234"})
    assert env.post("/api/live", json={"lat": 1, "lon": 2}).status_code == 401
    for _ in range(3):          # the second and third use the cache of checked PINs
        assert env.post("/api/live", json={"lat": 1, "lon": 2}, headers={"X-Kneedeck-Pin": "1234"}).status_code == 200
    assert env.post("/api/live", json={"lat": 1, "lon": 2}, headers={"X-Kneedeck-Pin": "9999"}).status_code == 401


def test_replay_track(env):
    pts = track(env.logbook, 1)
    assert len(pts) == 5 and [p["dt"] for p in pts] == [0, 60, 120, 180, 240]
    assert pts[0]["on_ground"] and not pts[2]["on_ground"]
    assert pts[2]["hdg"] == 0 and 140 < pts[2]["gs"] < 150 and pts[2]["vs"] > 1000     # 2.4 nm/min north, climbing
    assert 85 < pts[3]["hdg"] < 95                                                     # then east


def test_replay_runs(env):
    assert [f["id"] for f in env.get("/api/live/flights").json()] == [1]
    st = env.post("/api/live/replay", json={"speed": 120}).json()       # newest flight with a track
    assert st["running"] and st["flight"] == 1 and st["points"] == 5
    for _ in range(40):
        s = env.get("/api/live").json()
        if not s["replay"]["running"]:
            break
        time.sleep(0.1)
    assert s["replay"]["at"] == 5 and s["state"]["src"] == "replay" and s["state"]["aircraft"] == "C172"
    assert env.post("/api/live/replay", json={"flight": 2}).status_code == 422          # no track
    assert env.post("/api/live/replay", json={"flight": 9}).status_code == 404
    env.delete("/api/live/replay")
    assert env.get("/api/live").json()["state"] is None


def test_client_files_are_revalidated(tmp_path, isolated_machine):
    from fastapi.testclient import TestClient

    from kneedeck.app import create_app
    from kneedeck.config import load_settings
    c = TestClient(create_app(load_settings(data_dir=tmp_path / "data")))
    for path in ("/", "/app/map.js", "/config", "/i18n/it.json"):
        assert c.get(path).headers.get("cache-control") == "no-cache", path
    assert "cache-control" not in c.get("/vendor/leaflet/leaflet.min.js").headers
