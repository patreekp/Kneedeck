import json

from fastapi.testclient import TestClient

from kneedeck.app import create_app
from kneedeck.config import load_settings
from kneedeck.providers.charts import amdb


def fc(*features):
    return json.dumps({"type": "FeatureCollection", "features": list(features)})


def feat(geom_type, coords, **props):
    return {"type": "Feature", "geometry": {"type": geom_type, "coordinates": coords}, "properties": props}


def make_amdb(root):
    """amdbgen's layout: <root>/carte (PDFs, the configured chart folder) and <root>/build/<ICAO> (AMDB GeoJSON)."""
    (root / "carte").mkdir(parents=True)
    d = root / "build" / "DTTA"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({"icao": "DTTA", "name": "Carthage", "elevation_ft": 20.0,
                                                 "arp": [36.85, 10.23], "bbox": [10.20, 36.82, 10.27, 36.88],
                                                 "generator": "amdbgen 1.2.14"}))
    sq = [[[10.22, 36.84], [10.23, 36.84], [10.23, 36.86], [10.22, 36.86], [10.22, 36.84]]]
    (d / "runwayelement.geojson").write_text(fc(feat("Polygon", sq, idrwy="01/19")))
    (d / "taxiwayelement.geojson").write_text(fc(feat("MultiPolygon", [sq, sq], idlin="F")))
    (d / "taxiwayguidanceline.geojson").write_text(fc(feat("LineString", [[10.221, 36.85], [10.229, 36.85]], idlin="F")))
    (d / "parkingstandlocation.geojson").write_text(fc(feat("Point", [10.2251234567, 36.8512345678], idstd="H1")))
    (d / "runwaythreshold.geojson").write_text(fc(feat("Point", [10.225, 36.84], idthr="01", brngtrue=12.3)))
    (d / "apronelement.geojson").write_text("not json")          # a broken layer is skipped
    return root


def test_layout_reader(tmp_path):
    root = make_amdb(tmp_path / "amdbgen")
    d = amdb.find([root / "carte"], "dtta")
    assert d == root / "build" / "DTTA"
    lay = amdb.layout(d)
    assert lay["name"] == "Carthage" and lay["bbox"] == [[36.82, 10.20], [36.88, 10.27]]
    assert lay["rwy"][0]["n"] == "01/19" and lay["rwy"][0]["p"][0][0] == [36.84, 10.22]     # lat, lon
    assert len(lay["twy"]) == 2 and lay["apron"] == [] and lay["hold"] == []
    assert lay["stand"] == [{"n": "H1", "p": [36.851235, 10.225123], "brg": None}]
    assert lay["thr"][0]["brg"] == 12.3 and lay["guide"][0]["n"] == "F"
    assert amdb.find([root / "carte"], "LIRF") is None


def test_layout_api(tmp_path, isolated_machine):
    root = make_amdb(tmp_path / "amdbgen")
    c = TestClient(create_app(load_settings(data_dir=tmp_path / "data")))
    c.put("/api/config/providers/charts", json=[{"id": "folders", "enabled": True, "options": {"folders": str(root / "carte")}}])
    r = c.get("/api/layout/DTTA")
    assert r.status_code == 200 and r.json()["icao"] == "DTTA" and len(r.json()["stand"]) == 1
    assert c.get("/api/layout/LIRF").status_code == 404
