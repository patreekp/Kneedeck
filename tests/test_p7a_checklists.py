import json

import pytest
from fastapi.testclient import TestClient

from kneedeck.app import create_app
from kneedeck.config import load_settings
from kneedeck.modules.checklists.store import ChecklistError, normalize, slug
from kneedeck.security import PIN_KEY, hash_pin


def _client(data):
    return TestClient(create_app(load_settings(data_dir=data)))


DOC = {"aircraft": "Test Twin", "chapters": [{"title": "Normal", "sections": [{"title": "Start", "items": [
    {"k": "item", "t": "Battery", "v": "ON", "ind": 0, "imp": False},
    {"k": "item", "t": "Beacon", "v": "ON", "ind": 1, "imp": True},
    {"k": "warn", "t": "Prop area clear"},
    {"k": "row", "cells": ["ITT", "max 765"]},
]}]}]}


def test_normalize_is_canonical_and_strict():
    assert normalize(DOC) == DOC
    loose = {"aircraft": " X ", "extra": 1, "chapters": [{"title": "C", "info": 0, "sections": [{"title": "S", "items": [
        {"t": "A", "v": "B", "ind": True, "zzz": 1}, {"k": "sub", "t": "Sub", "v": "dropped"}]}]}]}
    assert normalize(loose) == {"aircraft": "X", "chapters": [{"title": "C", "sections": [{"title": "S", "items": [
        {"k": "item", "t": "A", "v": "B", "ind": 1, "imp": False}, {"k": "sub", "t": "Sub"}]}]}]}
    for bad in ({"chapters": []}, {"aircraft": "a", "chapters": {}}, {"aircraft": "a", "chapters": [{"title": "", "sections": []}]},
                {"aircraft": "a", "chapters": [{"title": "c", "sections": [{"title": "s", "items": [{"k": "boom", "t": "x"}]}]}]},
                {"aircraft": "a", "chapters": [{"title": "c", "sections": [{"title": "s", "items": [{"k": "item", "t": ""}]}]}]},
                {"aircraft": "a", "source": "../x.pdf", "chapters": []}):
        with pytest.raises(ChecklistError):
            normalize(bad)
    assert slug("TBM 850 · Più") == "tbm-850-piu"


def test_create_edit_duplicate_delete(tmp_path):
    c = _client(tmp_path)
    r = c.post("/api/checklists", json={"aircraft": "Test Twin"})
    assert r.status_code == 200 and r.json() == {"id": "test-twin"}
    assert c.post("/api/checklists", json={"aircraft": "Test Twin"}).json() == {"id": "test-twin-2"}

    assert c.put("/api/checklist/test-twin", json=DOC).json()["ok"]
    assert c.get("/api/checklist/test-twin").json() == DOC
    folder = tmp_path / "content" / "checklists"
    assert (folder / "test-twin.json.bak").is_file()            # previous version kept

    bad = dict(DOC, chapters=[{"title": "x", "sections": [{"title": "y", "items": [{"k": "nope", "t": "z"}]}]}])
    r = c.put("/api/checklist/test-twin", json=bad)
    assert r.status_code == 422 and "unknown kind" in r.json()["detail"]
    assert c.put("/api/checklist/test-twin", json=[1]).status_code == 422
    assert c.get("/api/checklist/test-twin").json() == DOC      # untouched

    # examples are read-only, but can be duplicated
    assert c.put("/api/checklist/generic-piston-single", json=DOC).status_code == 409
    dup = c.post("/api/checklists", json={"aircraft": "My piston", "copy_of": "generic-piston-single"}).json()["id"]
    d = c.get(f"/api/checklist/{dup}").json()
    assert d["aircraft"] == "My piston" and len(d["chapters"]) >= 1
    lst = {x["id"]: x for x in c.get("/api/checklists").json()}
    assert lst[dup]["example"] is False and lst["generic-piston-single"]["example"] is True

    assert c.delete("/api/checklist/test-twin-2").json()["ok"]
    assert "test-twin-2" not in {x["id"] for x in c.get("/api/checklists").json()}
    assert list((folder / ".trash").glob("test-twin-2-*.json"))
    assert c.delete("/api/checklist/nothing").status_code == 404


def test_source_pdf_attach_replace_remove(tmp_path):
    c = _client(tmp_path)
    cid = c.post("/api/checklists", json={"aircraft": "Twin"}).json()["id"]
    assert c.put(f"/api/checklist/{cid}/source?name=x.txt", content=b"%PDF-1").status_code == 422
    assert c.put(f"/api/checklist/{cid}/source?name=x.pdf", content=b"hello").status_code == 422
    r = c.put(f"/api/checklist/{cid}/source?name=Manual one.pdf", content=b"%PDF-1.4 one")
    assert r.json() == {"ok": True, "source": "Manual one.pdf"}
    assert c.get(f"/api/checklist/{cid}/source").content == b"%PDF-1.4 one"
    # saving the content keeps the PDF, whatever the body says
    assert c.put(f"/api/checklist/{cid}", json=dict(DOC, source="other.pdf")).status_code == 200
    assert c.get(f"/api/checklist/{cid}").json()["source"] == "Manual one.pdf"
    # a copy shares the same PDF: replacing it on the original leaves the copy's file alone
    dup = c.post("/api/checklists", json={"aircraft": "Twin copy", "copy_of": cid}).json()["id"]
    c.put(f"/api/checklist/{cid}/source?name=two.pdf", content=b"%PDF-1.4 two")
    folder = tmp_path / "content" / "checklists"
    assert (folder / "Manual one.pdf").is_file() and (folder / "two.pdf").is_file()
    assert c.get(f"/api/checklist/{dup}/source").content == b"%PDF-1.4 one"
    assert c.delete(f"/api/checklist/{cid}/source").json()["ok"]
    assert not (folder / "two.pdf").exists() and "source" not in c.get(f"/api/checklist/{cid}").json()
    assert c.get(f"/api/checklist/{cid}/source").status_code == 404


def test_editing_needs_the_pin(tmp_path):
    c = _client(tmp_path)
    cid = c.post("/api/checklists", json={"aircraft": "Twin"}).json()["id"]
    c.app.state.settings.set_secrets({PIN_KEY: hash_pin("1234")})
    assert c.put(f"/api/checklist/{cid}", json=DOC).status_code == 401
    assert c.post("/api/checklists", json={"aircraft": "B"}).status_code == 401
    assert c.delete(f"/api/checklist/{cid}").status_code == 401
    assert c.put(f"/api/checklist/{cid}", json=DOC, headers={"X-Kneedeck-Pin": "1234"}).status_code == 200
    assert c.get(f"/api/checklist/{cid}").status_code == 200    # reading stays free


def test_examples_are_valid():
    from kneedeck.api_content import EXAMPLES
    for p in EXAMPLES.glob("*.json"):
        d = json.loads(p.read_text(encoding="utf-8"))
        assert normalize(d)["aircraft"] == d["aircraft"]
