from fastapi.testclient import TestClient

from kneedeck.app import create_app
from kneedeck.config import load_settings
from kneedeck.core.aircraft import matches, normalize
from kneedeck.schema import ValidationError
from kneedeck.security import PIN_KEY, hash_pin


def _client(data):
    return TestClient(create_app(load_settings(data_dir=data)))


def test_normalize_and_match():
    d = normalize({"name": " TBM ", "match": "TBM 850, tbm8", "tas": "300", "ff": "58.5", "junk": 1})
    assert d["name"] == "TBM" and d["tas"] == 300 and d["ff"] == 58.5 and d["reserve_min"] == 45 and "junk" not in d
    for bad in ({"match": "x"}, {"name": "x", "tas": -5}, {"name": "x", "fuel_unit": "pints"}, {"name": "x", "ff": "lots"}):
        try:
            normalize(bad)
            raise AssertionError(bad)
        except ValidationError:
            pass
    assert matches(d, "Black Square TBM 850 Asobo livery") and matches(d, "TBM8")
    assert not matches(d, "Cessna 172") and not matches({"match": ""}, "TBM") and not matches(d, "")


def test_profiles_api(tmp_path):
    c = _client(tmp_path)
    j = c.get("/api/aircraft").json()
    assert {f["key"] for f in j["fields"]} >= {"name", "match", "tas", "ff", "checklist", "min_rwy"}
    ex = {p["id"]: p for p in j["profiles"]}
    assert ex["generic-piston-single"]["example"] and ex["generic-piston-single"]["checklist"] == "generic-piston-single"

    assert c.post("/api/aircraft", json={"name": "TBM 850"}).json() == {"id": "tbm-850"}
    r = c.put("/api/aircraft/tbm-850", json={"name": "TBM 850", "match": "TBM", "tas": 300, "ff": 60, "fuel_type": "jet-a"})
    assert r.status_code == 200 and r.json()["tas"] == 300
    r = c.put("/api/aircraft/tbm-850", json={"name": "TBM 850", "tas": 99999})
    assert r.status_code == 422 and "tas" in r.json()["detail"]["errors"]
    assert c.put("/api/aircraft/generic-piston-single", json={"name": "x"}).status_code == 409

    dup = c.post("/api/aircraft", json={"name": "My trainer", "copy_of": "generic-piston-single"}).json()["id"]
    prof = {p["id"]: p for p in c.get("/api/aircraft").json()["profiles"]}
    assert prof[dup]["tas"] == 110 and prof[dup]["name"] == "My trainer" and not prof[dup]["example"]
    assert prof["tbm-850"]["fuel_type"] == "jet-a"

    assert c.delete(f"/api/aircraft/{dup}").json()["ok"]
    assert dup not in {p["id"] for p in c.get("/api/aircraft").json()["profiles"]}
    assert c.delete("/api/aircraft/nothing").status_code == 404

    c.app.state.settings.set_secrets({PIN_KEY: hash_pin("1234")})
    assert c.put("/api/aircraft/tbm-850", json={"name": "B"}).status_code == 401
    assert c.get("/api/aircraft").status_code == 200
