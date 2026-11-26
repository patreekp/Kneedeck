import json
import re
from pathlib import Path

from fastapi.testclient import TestClient

from kneedeck.app import create_app
from kneedeck.config import load_settings
from kneedeck.providers.plans.service import flight_key


def _client(data):
    return TestClient(create_app(load_settings(data_dir=data)))


def test_app_page_loads_every_script(tmp_path):
    c = _client(tmp_path)
    html = c.get("/").text
    srcs = re.findall(r'<script src="([^"]+)"', html) + re.findall(r'<link rel="stylesheet" href="([^"]+)"', html)
    assert "/app/main.js" in srcs and len(srcs) >= 8
    for s in srcs:
        assert c.get(s).status_code == 200, s
    assert c.get("/vendor/leaflet/leaflet.min.js").status_code == 200


def test_example_checklist_and_user_override(tmp_path):
    c = _client(tmp_path)
    lst = c.get("/api/checklists").json()
    ex = next(x for x in lst if x["id"] == "generic-piston-single")
    assert ex["example"] is True and ex["source"] is False
    cl = c.get("/api/checklist/generic-piston-single").json()
    assert cl["chapters"][0]["sections"][0]["items"][0]["k"] == "item"

    own = tmp_path / "content" / "checklists"
    own.mkdir(parents=True)
    (own / "generic-piston-single.json").write_text(json.dumps(
        {"aircraft": "Mine", "source": "mine.pdf", "chapters": []}), encoding="utf-8")
    (own / "mine.pdf").write_bytes(b"%PDF-1.4 x")
    lst = {x["id"]: x for x in c.get("/api/checklists").json()}
    assert lst["generic-piston-single"]["aircraft"] == "Mine" and lst["generic-piston-single"]["source"] is True
    assert c.get("/api/checklist/generic-piston-single/source").content.startswith(b"%PDF")
    assert c.get("/api/checklist/nope").status_code == 404


def test_checklists_module_off(tmp_path):
    c = _client(tmp_path)
    c.put("/api/config/modules/checklists", json={"enabled": False})
    assert c.get("/api/checklists").status_code == 404


def test_kneeboard_and_board_per_flight(tmp_path):
    c = _client(tmp_path)
    assert c.get("/api/kneeboard/LIRA-DTTA-abc123").json() is None
    assert c.put("/api/kneeboard/LIRA-DTTA-abc123", json={"from": "LIRA"}).json() == {"ok": True}
    assert c.get("/api/kneeboard/LIRA-DTTA-abc123").json() == {"from": "LIRA"}
    assert c.put("/api/board/scratch", json={"strokes": [{"c": "#fff", "w": 3, "p": [[0, 0]]}]}).status_code == 200
    assert len(c.get("/api/board/scratch").json()["strokes"]) == 1
    assert c.put("/api/kneeboard/../../x", json={}).status_code in (404, 405, 422)   # never written
    assert c.put("/api/kneeboard/bad%20key", json={}).status_code == 422
    assert c.put("/api/kneeboard/k", content=b"not json", headers={"Content-Type": "application/json"}).status_code == 422
    c.put("/api/config/modules/kneeboard", json={"enabled": False})
    assert c.get("/api/kneeboard/k").status_code == 404


def test_flight_key_is_stable_and_safe():
    plan = {"dep": "LIRA", "arr": "DTTA", "title": "LIRA → DTTA"}
    k = flight_key("folders:0/a b/x.lnmpln", plan)
    assert k == flight_key("folders:0/a b/x.lnmpln", plan) and re.fullmatch(r"LIRA-DTTA-[0-9a-f]{6}", k)
    assert flight_key(None, plan).startswith("LIRA-DTTA-")


def test_translations_complete():
    en = json.loads(Path("kneedeck/web/i18n/en.json").read_text(encoding="utf-8"))
    it = json.loads(Path("kneedeck/web/i18n/it.json").read_text(encoding="utf-8"))
    structured = [k for k in en if "." in k and " " not in k]       # cfg.*, prov.*, ... keys must exist in both
    assert all(k in it for k in structured), [k for k in structured if k not in it]
    for k, v in it.items():                                           # placeholders kept in translations
        assert set(re.findall(r"\{\w+\}", k)) <= set(re.findall(r"\{\w+\}", v)) or "." in k, k
