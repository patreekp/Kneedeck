import datetime
import time

import pytest
from conftest import OA_TEXTS, make_lnm_db
from fastapi.testclient import TestClient

from kneedeck.app import create_app
from kneedeck.config import load_settings
from kneedeck.core.geo import magnetic
from kneedeck.core.magvar import wmm_magvar
from kneedeck.core.navmodel import com_type, country_for_ident, surface_text
from kneedeck.providers.navdata import ourairports
from kneedeck.providers.navdata.lnm import _parse_aliases


def _client(data_dir):
    return TestClient(create_app(load_settings(data_dir=data_dir)))


@pytest.fixture
def lnm_client(tmp_path):
    db = make_lnm_db(tmp_path / "lnm.sqlite")
    c = _client(tmp_path / "data")
    r = c.put("/api/config/providers/navdata", json=[
        {"id": "lnm", "enabled": True, "options": {"db_path": str(db), "aliases": "LIRA=TEST"}},
        {"id": "ourairports", "enabled": False}])
    assert r.status_code == 200, r.text
    return c


@pytest.fixture
def oa_client(tmp_path):
    data = tmp_path / "data"
    p = data / "cache" / "ourairports" / "ourairports.sqlite"
    p.parent.mkdir(parents=True)
    assert ourairports.build_database(p, OA_TEXTS) == 4
    return _client(data)


# ---------------------------------------------------------------- normalisation
def test_normalisation():
    assert com_type("T") == "TWR" and com_type("CLD") == "CLR" and com_type("UNIC") == "UNICOM"
    assert com_type("whatever") == "OTHER"
    assert surface_text("ASPH-TURF") == ("Asphalt", True)
    assert surface_text("TURF-G") == ("Grass", False)
    assert surface_text("CONC") == ("Concrete", True)
    assert surface_text("??") == ("Unknown", False)
    assert country_for_ident("LIRA") == "Italy" and country_for_ident("KJFK") == "United States"
    assert _parse_aliases("flls=FLKK; A = B ,bad") == {"FLLS": "FLKK", "A": "B"}


# ---------------------------------------------------------------- defaults
def test_defaults_without_anything(tmp_path):
    c = _client(tmp_path)
    nav = {p["id"]: p for p in c.get("/api/config").json()["providers"]["navdata"]}
    assert nav["lnm"]["enabled"] is False                       # no LNM on this machine
    assert nav["ourairports"]["enabled"] is True
    assert nav["ourairports"]["health"]["status"] == "warning"  # not downloaded yet
    assert c.get("/api/apt/LIRA").status_code == 404
    assert c.get("/api/search?q=rom").json() == {"airports": [], "navaids": [], "atc": []}


def test_lnm_autodetected(tmp_path, isolated_machine):
    d = isolated_machine / "ABarthel" / "little_navmap_db"
    d.mkdir(parents=True)
    make_lnm_db(d / "little_navmap_msfs.sqlite")
    nav = {p["id"]: p for p in _client(tmp_path).get("/api/config").json()["providers"]["navdata"]}
    assert nav["lnm"]["enabled"] is True and nav["lnm"]["health"]["status"] == "ok"
    assert nav["lnm"]["health"]["params"]["file"] == "little_navmap_msfs.sqlite"


def test_lnm_navigraph_db_not_autodetected(tmp_path, isolated_machine):
    d = isolated_machine / "ABarthel" / "little_navmap_db"
    d.mkdir(parents=True)
    make_lnm_db(d / "little_navmap_navigraph.sqlite")   # old AIRAC shipped with LNM
    nav = {p["id"]: p for p in _client(tmp_path).get("/api/config").json()["providers"]["navdata"]}
    assert nav["lnm"]["enabled"] is False


def test_defaults_shown_for_unsaved_provider(tmp_path):
    oa = next(p for p in _client(tmp_path).get("/api/config").json()["providers"]["navdata"] if p["id"] == "ourairports")
    assert oa["options"] == {"url": ourairports.DEFAULT_URL, "heliports": False}


# ---------------------------------------------------------------- LNM
def test_lnm_airport(lnm_client):
    a = lnm_client.get("/api/apt/LIRA").json()      # alias LIRA -> TEST in the sim database
    assert a["ident"] == "TEST" and a["icao"] == "LIRA" and a["source"] == "lnm"
    assert a["country"] == "Italy" and a["elev"] == 427 and a["ta"] == 6000 and a["fuel"] == ["AVGAS", "JET A"]
    assert [c["type"] for c in a["coms"]] == ["ATIS", "GND", "TWR"]
    assert a["coms"][2]["list"][0]["f"] == "118.100"
    r = a["rwys"][0]
    assert r["ends"] == ["15", "33"] and r["surf"] == "Asphalt" and r["hard"]
    assert r["hdg"] == ["148", "328"] and r["thdg"] == [152.0, 332.0]
    assert r["ils"] == [{"rwy": "15", "id": "ICI", "f": "110.300", "crs": "148"}]
    assert {"name": "ILS", "rwy": "15"} in a["apps"] and {"name": "VOR/DME Z", "rwy": "33"} in a["apps"]
    assert not any(x["name"].startswith("RNAV") for x in a["apps"])   # GPS A/D are filtered out


def test_lnm_search_radial_map_atc(lnm_client):
    s = lnm_client.get("/api/search?q=test").json()
    assert s["airports"][0]["icao"] == "LIRA"         # reported with the real ICAO, not the sim ident
    assert {n["ident"] for n in s["navaids"]} == {"TVR", "TDM", "TN"}
    assert lnm_client.get("/api/search?q=roma").json()["atc"][0]["freq"] == "127.600"

    r = lnm_client.get("/api/radial?q=TN&dest=LIRA").json()
    assert r["point"]["desc"].startswith("TN NDB")
    assert next(v["id"] for v in r["vors"]) == "TVR"
    assert r["vors"][0]["radial"] is not None and r["vors"][1]["radial"] is None   # DME only: no radial
    assert r["dest"]["id"] == "LIRA" and r["dest"]["dist"] > 0

    m = lnm_client.get("/api/map?bbox=41,12,43,13&z=8&layers=apt,vor,ndb,atc").json()
    assert {a["id"] for a in m["apt"]} == {"LIRA"}     # z8: hard runways only; alias shown as LIRA
    assert {v["id"] for v in m["vor"]} == {"TVR", "TDM"} and m["ndb"][0]["freq"] == "395"
    assert m["asp"][0]["freq"] == "127.600"

    atc = lnm_client.app.state.navdata.route_atc([(41.5, 11.5), (42.5, 12.5)], 5000)
    assert atc == [{"name": "ROMA CONTROL", "freq": "127.600", "fir": "LIRR", "country": "Italy", "nm": 0}]


def test_lnm_missing_file_is_an_error_not_a_crash(tmp_path):
    c = _client(tmp_path)
    c.put("/api/config/providers/navdata", json=[{"id": "lnm", "enabled": True, "options": {"db_path": "C:/nope.sqlite"}}])
    lnm = next(p for p in c.get("/api/config").json()["providers"]["navdata"] if p["id"] == "lnm")
    assert lnm["health"]["status"] == "error"
    assert c.get("/api/apt/LIRA").status_code == 404


# ---------------------------------------------------------------- OurAirports
def test_oa_airport(oa_client):
    a = oa_client.get("/api/apt/LIRA").json()
    assert a["source"] == "ourairports" and a["country"] == "Italy" and a["city"] == "Rome"
    assert 3.5 <= a["magvar"] <= 4.8                                   # World Magnetic Model, ~4.1 E in 2026
    r = a["rwys"][0]
    assert r["ends"] == ["15", "33"] and r["hdg"] == [magnetic(152, a["magvar"]), magnetic(332, a["magvar"])]
    assert r["hdg"][0] in ("147", "148", "149") and r["surf"] == "Asphalt"
    assert [c["type"] for c in a["coms"]] == ["ATIS", "CLR", "TWR", "UNICOM"]
    small = oa_client.get("/api/apt/LIXX").json()                       # found by GPS code
    assert len(small["rwys"]) == 1 and small["rwys"][0]["hdg"] == [None, None]   # closed runway dropped, no heading
    assert 2.5 <= oa_client.get("/api/apt/DTTA").json()["magvar"] <= 4.0


def test_wmm_fixed_date():
    d = datetime.date(2026, 11, 24)
    assert wmm_magvar(36.851, 10.227, d) == 3.4      # Tunis
    assert wmm_magvar(40.640, -73.779, d) == -12.5   # New York: west is negative
    assert magnetic(148.5, 0) == "149" and magnetic(0.2, 0) == "360"


def test_oa_search_and_radial(oa_client):
    s = oa_client.get("/api/search?q=roma").json()
    assert [a["icao"] for a in s["airports"]] == ["LIXX"]               # heliport hidden by default
    assert oa_client.get("/api/search?q=OST").json()["navaids"][0]["freq"] == "114.90"
    r = oa_client.get("/api/radial?q=LIRA").json()
    assert r["vors"][0]["id"] == "OST" and r["vors"][0]["radial"]


def test_fallback_lnm_then_oa(tmp_path):
    data = tmp_path / "data"
    p = data / "cache" / "ourairports" / "ourairports.sqlite"
    p.parent.mkdir(parents=True)
    ourairports.build_database(p, OA_TEXTS)
    db = make_lnm_db(tmp_path / "lnm.sqlite")
    c = _client(data)
    c.put("/api/config/providers/navdata", json=[
        {"id": "lnm", "enabled": True, "options": {"db_path": str(db), "aliases": "LIRA=TEST"}},
        {"id": "ourairports", "enabled": True}])
    assert c.get("/api/apt/LIRA").json()["source"] == "lnm"
    assert c.get("/api/apt/DTTA").json()["source"] == "ourairports"     # not in the sim database
    s = c.get("/api/search?q=LIRA").json()
    assert len([a for a in s["airports"] if a["icao"] == "LIRA"]) == 1  # merged without duplicates


def test_oa_download_action(tmp_path, monkeypatch):
    class Resp:
        def __init__(self, url):
            self.body = OA_TEXTS[url.rsplit("/", 1)[1][:-4]].encode()

        def read(self):
            return self.body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(ourairports.urllib.request, "urlopen", lambda req, timeout: Resp(req.full_url))
    c = _client(tmp_path)
    assert c.post("/api/config/providers/navdata/ourairports/actions/download").json()["running"] is True
    for _ in range(100):
        task = next(p for p in c.get("/api/config/providers/navdata").json() if p["id"] == "ourairports")["task"]
        if not task["running"]:
            break
        time.sleep(0.05)
    assert task["error"] is None and (task["message"], task["params"]) == ("prov.oa.t.done", {"n": 4})
    assert c.get("/api/apt/LIRA").json()["source"] == "ourairports"
    assert c.post("/api/config/providers/navdata/ourairports/actions/nope").status_code == 404
