import io
import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from kneedeck.app import create_app
from kneedeck.config import load_settings
from kneedeck.providers.charts import classify
from kneedeck.providers.tiles import basemaps, darken_png
from kneedeck.providers.weather import aviationweather

PDF = b"%PDF-1.4\n%fake\n"


def _client(data):
    return TestClient(create_app(load_settings(data_dir=data)))


# ---------------------------------------------------------------- charts
@pytest.mark.parametrize("stem,kind,label,rwy", [
    ("DTTA-ADC", "diagram", "Aerodrome chart", ""),
    ("DTTA-APP-ILS_Z_RWY_01", "approach", "ILS Z RWY 01", "01"),
    ("DTTA-SID-ABC1A", "sid", "ABC1A", ""),
    ("DAAG-RW23", "approach", "Approach RWY 23", "23"),
    ("LIRA_Aerodrome_Chart", "diagram", "Aerodrome Chart", ""),
    ("LIRA RNP RWY 15", "approach", "RNP RWY 15", "15"),
    ("LIRA STAR ROM 2A", "star", "STAR ROM 2A", ""),
    ("LIRA VAC 2024", "other", "VAC 2024", ""),
])
def test_classify(stem, kind, label, rwy):
    assert classify(stem, stem[:4]) == {"kind": kind, "label": label, "rwy": rwy}


@pytest.fixture
def charts_env(tmp_path):
    a = tmp_path / "amdbgen" / "DTTA"
    a.mkdir(parents=True)
    for n in ("DTTA-ADC.pdf", "DTTA-APP-ILS_Z_RWY_01.pdf", "DTTA-APP-VOR_RWY_19.pdf", "notes.txt"):
        (a / n).write_bytes(PDF)
    custom = tmp_path / "custom"
    custom.mkdir()
    (custom / "DTTA_VAC.pdf").write_bytes(PDF)                 # flat layout
    (custom / "DTTA").mkdir()
    (custom / "DTTA" / "DTTA-ADC.pdf").write_bytes(PDF)        # duplicate of a higher folder: hidden
    c = _client(tmp_path / "data")
    r = c.put("/api/config/providers/charts", json=[
        {"id": "folders", "enabled": True, "options": {"folders": f"{tmp_path / 'amdbgen'};{custom}"}}])
    assert r.status_code == 200
    return c


def test_chart_listing_and_file(charts_env):
    lst = charts_env.get("/api/charts/dtta").json()
    assert [(c["kind"], c["label"]) for c in lst] == [
        ("diagram", "Aerodrome chart"), ("approach", "ILS Z RWY 01"), ("approach", "VOR RWY 19"), ("other", "VAC")]
    r = charts_env.get(lst[0]["url"])
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf" and r.content == PDF
    assert charts_env.get("/charts/file/folders:1/../../secret.pdf").status_code == 404
    assert charts_env.get("/charts/file/folders:1/DTTA/notes.txt").status_code == 404


def test_airport_includes_charts_even_if_unknown(charts_env):
    a = charts_env.get("/api/apt/DTTA").json()          # no navdata source has DTTA
    assert a["missing"] is True and len(a["charts"]) == 4
    assert charts_env.get("/api/apt/ZZZZ").status_code == 404


def test_charts_health(charts_env, tmp_path):
    p = next(x for x in charts_env.get("/api/config").json()["providers"]["charts"] if x["id"] == "folders")
    assert p["health"]["status"] == "ok" and p["health"]["params"]["n"] == 2
    charts_env.put("/api/config/providers/charts", json=[{"id": "folders", "enabled": True, "options": {"folders": "C:/nope"}}])
    p = next(x for x in charts_env.get("/api/config").json()["providers"]["charts"] if x["id"] == "folders")
    assert p["health"]["status"] == "warning"


# ---------------------------------------------------------------- weather
OBS = {"LIRA": {"icaoId": "LIRA", "lat": 41.8, "lon": 12.59, "rawOb": "LIRA 241050Z 15008KT CAVOK 14/08 Q1018"},
       "NEAR": {"icaoId": "NEAR", "lat": 36.9, "lon": 10.3, "rawOb": "NEAR ..."}}


class FakeHTTP:
    def __init__(self):
        self.calls = []

    def __call__(self, req, timeout):
        url = req.full_url
        self.calls.append(url)
        if "ids=" in url:
            ids = url.split("ids=")[1].split("&")[0].split(",")
            body = [OBS[i] for i in ids if i in OBS]
        else:
            body = [OBS["NEAR"]]
        return io.BytesIO(json.dumps(body).encode())


def test_weather_refresh_and_saved_copy(tmp_path, monkeypatch):
    fake = FakeHTTP()
    monkeypatch.setattr(aviationweather.urllib.request, "urlopen", fake)
    c = _client(tmp_path)
    assert c.get("/api/wx?ids=LIRA").json() == {}                       # nothing saved, and no network call
    assert fake.calls == []
    # DTTA has no METAR and no known position (no navdata source): reported as missing
    r = c.put("/api/wx", json={"ids": ["lira", "DTTA", "bad id!"]}).json()
    assert r["LIRA"]["metar"]["rawOb"].startswith("LIRA") and r["LIRA"]["dist"] == 0
    assert r["DTTA"]["metar"] is None and "bad id!" not in r
    assert c.get("/api/wx?ids=LIRA,DTTA").json()["LIRA"]["from"] == "LIRA"   # saved copy
    assert len(fake.calls) == 1


def test_weather_nearest_station(tmp_path, monkeypatch):
    from conftest import OA_TEXTS

    from kneedeck.providers.navdata import ourairports
    p = tmp_path / "cache" / "ourairports" / "ourairports.sqlite"
    p.parent.mkdir(parents=True)
    ourairports.build_database(p, OA_TEXTS)
    monkeypatch.setattr(aviationweather.urllib.request, "urlopen", FakeHTTP())
    r = _client(tmp_path).put("/api/wx", json={"ids": ["DTTA"]}).json()
    assert r["DTTA"]["from"] == "NEAR" and 0 < r["DTTA"]["dist"] <= 80


def test_weather_no_source(tmp_path):
    c = _client(tmp_path)
    c.put("/api/config/providers/weather", json=[{"id": "aviationweather", "enabled": False}])
    assert c.put("/api/wx", json={"ids": ["LIRA"]}).status_code == 409


# ---------------------------------------------------------------- tiles
def _png(color):
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), color).save(buf, "PNG")
    return buf.getvalue()


def test_tiles_cache_dark_and_carto(tmp_path, monkeypatch):
    calls = []

    def fake(url):
        calls.append(url)
        return _png((240, 240, 230))

    monkeypatch.setattr(basemaps, "_download", fake)
    c = _client(tmp_path)
    assert [s["id"] for s in c.get("/api/map/styles").json()] == ["osm", "osm-dark"]   # no CARTO key
    r = c.get("/tiles/osm/5/10/12.png")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert c.get("/tiles/osm/5/10/12.png").content == r.content and len(calls) == 1     # cached
    dark = Image.open(io.BytesIO(c.get("/tiles/osm-dark/5/10/12.png").content)).getpixel((0, 0))
    assert sum(dark) < 150                                                               # light map became dark
    assert c.get("/tiles/nope/5/1/1.png").status_code == 404
    assert c.get("/tiles/osm/3/99/1.png").status_code == 404                             # x out of range

    r = c.put("/api/config/providers/tiles", json=[{"id": "osm", "enabled": True},
                                                   {"id": "carto", "enabled": True, "secrets": {"api_key": "k3y"}}])
    assert r.status_code == 200
    assert "carto-dark" in [s["id"] for s in c.get("/api/map/styles").json()]
    c.get("/tiles/carto-dark/2/1/1.png")
    assert calls[-1].endswith("/dark_all/2/1/1.png?key=k3y")
    assert "k3y" not in c.get("/api/config").text and "k3y" not in c.get("/api/map/styles").text


def test_darken_png_keeps_size():
    out = Image.open(io.BytesIO(darken_png(_png((255, 255, 255)))))
    assert out.size == (4, 4)
