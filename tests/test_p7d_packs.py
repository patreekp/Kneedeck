import json

from fastapi.testclient import TestClient

from kneedeck.app import create_app
from kneedeck.config import load_settings
from kneedeck.security import PIN_KEY, hash_pin


def _client(data):
    return TestClient(create_app(load_settings(data_dir=data)))


def test_export_import_roundtrip(tmp_path):
    a = _client(tmp_path / "a")
    cid = a.post("/api/checklists", json={"aircraft": "Twin", "copy_of": "generic-turboprop-single"}).json()["id"]
    a.put(f"/api/checklist/{cid}/source?name=manual.pdf", content=b"%PDF-1.4 x")
    pid = a.post("/api/aircraft", json={"name": "Twin"}).json()["id"]
    a.put(f"/api/aircraft/{pid}", json={"name": "Twin", "match": "twin", "reg": "I-ABCD", "callsign": "ABCD",
                                        "checklist": cid, "tas": 200, "ff": 40})
    r = a.get(f"/api/pack?profile={pid}")
    assert r.status_code == 200 and 'filename="twin.kneedeck.json"' in r.headers["content-disposition"]
    pack = r.json()
    assert pack["kneedeck_pack"] == 1 and pack["profile"]["tas"] == 200
    assert pack["profile"]["reg"] == "" and pack["profile"]["callsign"] == ""      # personal data stays home
    assert "source" not in pack["checklist"] and pack["checklist"]["aircraft"] == "Twin"

    # a friend with a checklist and a profile of the same name: nothing is overwritten
    b = _client(tmp_path / "b")
    b.post("/api/checklists", json={"aircraft": "Twin"})
    b.post("/api/aircraft", json={"name": "Twin"})
    got = b.post("/api/pack", content=json.dumps(pack)).json()
    assert got == {"checklist": "twin-2", "profile": "twin-2"}
    prof = {p["id"]: p for p in b.get("/api/aircraft").json()["profiles"]}["twin-2"]
    assert prof["checklist"] == "twin-2" and prof["ff"] == 40
    assert b.get("/api/checklist/twin-2").json()["chapters"] == pack["checklist"]["chapters"]

    # a checklist alone, an example included
    only = b.get("/api/pack?checklist=generic-piston-single").json()
    assert set(only) == {"kneedeck_pack", "checklist"}
    assert b.post("/api/pack", content=json.dumps(only)).json() == {"checklist": "generic-single-engine-piston-example"}


def test_bad_packs(tmp_path):
    c = _client(tmp_path)
    assert c.get("/api/pack").status_code == 422
    assert c.get("/api/pack?profile=nope").status_code == 404
    for body, code in ((b"hello", 422), (b"[]", 422), (json.dumps({"kneedeck_pack": 9}).encode(), 422),
                       (json.dumps({"kneedeck_pack": 1}).encode(), 422),
                       (json.dumps({"kneedeck_pack": 1, "checklist": {"aircraft": "x", "chapters": "no"}}).encode(), 422),
                       (json.dumps({"kneedeck_pack": 1, "checklist": {"aircraft": "x", "chapters": []},
                                    "profile": {"name": "x", "tas": -1}}).encode(), 422)):
        assert c.post("/api/pack", content=body).status_code == code, body
    # nothing written by the refused packs
    assert not (tmp_path / "content" / "checklists").exists() or not list((tmp_path / "content" / "checklists").glob("*.json"))
    # a profile alone whose checklist does not exist here
    r = c.post("/api/pack", content=json.dumps({"kneedeck_pack": 1, "profile": {"name": "Solo", "checklist": "missing"}}))
    assert r.json() == {"profile": "solo"}
    assert {p["id"]: p for p in c.get("/api/aircraft").json()["profiles"]}["solo"]["checklist"] == ""
    c.app.state.settings.set_secrets({PIN_KEY: hash_pin("1234")})
    assert c.post("/api/pack", content=json.dumps({"kneedeck_pack": 1, "profile": {"name": "B"}})).status_code == 401


def test_turboprop_example_is_linked(tmp_path):
    c = _client(tmp_path)
    prof = {p["id"]: p for p in c.get("/api/aircraft").json()["profiles"]}["generic-turboprop-single"]
    assert prof["checklist"] == "generic-turboprop-single"
    assert c.get("/api/checklist/generic-turboprop-single").json()["chapters"][1]["title"] == "Normal procedures"
