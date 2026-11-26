import io
import zipfile

import pytest
from test_p6a_tour import TOUR_IT, env  # noqa: F401 - the fixture is used by name

from kneedeck.modules.tour.core import TourError, parse_details, read_table


def make_xlsx(rows: list[list]) -> bytes:
    """A minimal .xlsx as Excel writes it: shared strings for text, numbers inline, cells addressed by ref."""
    strings: list[str] = []
    xml_rows = []
    for r, row in enumerate(rows, 1):
        cells = []
        for c, v in enumerate(row):
            ref = "ABCDEFGHIJKLMNOP"[c] + str(r)
            if v is None:
                continue                       # empty cells are left out, as Excel does
            if isinstance(v, (int, float)):
                cells.append(f'<c r="{ref}"><v>{v}</v></c>')
            else:
                strings.append(v)
                cells.append(f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>')
        xml_rows.append(f'<row r="{r}">{"".join(cells)}</row>')
    m = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook {m} xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                                      '<sheets><sheet name="Africa" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/sharedStrings.xml", f"<sst {m}>" + "".join(f"<si><t>{s}</t></si>" for s in strings) + "</sst>")
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {m}><sheetData>{''.join(xml_rows)}</sheetData></worksheet>")
    return buf.getvalue()


# the columns of the old EFB's Africa_tratte_alternati.xlsx
HDR = ["N", "Fatto", "Da", "A", "Aeroporto di arrivo", "Punti di interesse", "Waypoint (ID: lat, lon)", "nm", "Minuti",
       "Quota VFR (ft)", "Note", "Alternato 1", "Alternato 2", "Verifica MSFS 2020"]
DETAILS = make_xlsx([
    HDR,
    [3, None, "LIBP", "DTTA", "Carthage", "Capo Bon + Cartagine", "CAPBON: 37.08, 11.05|CARTH: 36.85, 10.33", 290, 98, 4500,
     None, "DTTI Bizerte \u2013 30 nm", None, "rwy 01 missing in MSFS"],
    [4, None, "DTTA", "DTTF", "Gafsa", "Kairouan", "KAIR: 35.68, 10.10", 165.0, 57, 5500, None, None, None, None],
    [5, None, "XXXX", "DAAG", "", None, None, 200, 70, None, None, None, None, None],     # airports differ from the tour
    [99, None, "AAAA", "BBBB", "", None, None, 100, None, None, None, None, None, None],  # not in the tour
])


def test_xlsx_reader():
    rows = read_table(DETAILS)
    assert len(rows) == 4 and rows[0]["N"] == "3" and rows[0]["Fatto"] == "" and rows[1]["nm"] == "165"
    assert rows[0]["Alternato 1"] == "DTTI Bizerte \u2013 30 nm"
    with pytest.raises(TourError):
        read_table(b"PK\x03\x04 not really a zip")


def test_parse_details():
    d = parse_details(DETAILS)
    assert d["3"]["wpts"] == [{"id": "CAPBON", "lat": 37.08, "lon": 11.05}, {"id": "CARTH", "lat": 36.85, "lon": 10.33}]
    assert d["3"]["poi"] == ["Capo Bon", "Cartagine"] and d["3"]["min"] == 98 and d["3"]["alt"] == 4500
    assert d["3"]["checks"] == ["rwy 01 missing in MSFS"]
    with pytest.raises(TourError):
        parse_details(b"numero;partenza;arrivo\n1;LIRA;LIRF\n")         # no detail columns


def test_import_details_and_legs(env):  # noqa: F811
    assert env.post("/api/tour/details", content=DETAILS).status_code == 409   # tour first
    env.post("/api/tour/import", content=TOUR_IT.encode())
    r = env.post("/api/tour/details", content=DETAILS).json()
    assert r == {"rows": 4, "matched": 3, "unmatched": ["99"], "different_airports": ["5"]}
    legs = {x["n"]: x for x in env.get("/api/tour").json()["legs"]}
    assert legs["3"]["nm"] == 290 and legs["3"]["min"] == 98 and len(legs["3"]["wpts"]) == 2
    assert legs["3"]["alts"] == ["DTTI"]                 # from the tour file, not overwritten by the details
    assert "wpts" not in legs["1"]


def test_tour_file_as_xlsx_with_detail_columns(env):  # noqa: F811
    data = make_xlsx([["numero", "continente", "partenza", "arrivo", "Alternato 1", "Minuti", "Waypoint (ID: lat, lon)"],
                      [1, "Africa", "lira", "TEST", "DA14 Mostaganem \u2013 25 nm", 40, "X1: 41.5, 12.6"]])
    assert env.post("/api/tour/import", content=data).json()["legs"] == 1
    leg = env.get("/api/tour").json()["legs"][0]
    assert (leg["dep"], leg["alts"], leg["min"], leg["wpts"][0]["id"]) == ("LIRA", ["DA14"], 40, "X1")


def test_tour_map_uses_details_and_language(env):  # noqa: F811
    env.post("/api/tour/import", content=TOUR_IT.encode())
    env.post("/api/tour/details", content=make_xlsx([HDR[:10], [6, None, "TEST", "XXSM", "", "Colosseo", "COLOS: 41.89, 12.49",
                                                                 25, 12, 3500]]))

    def kml():
        z = zipfile.ZipFile(io.BytesIO(env.get("/api/tour/export/tour.kmz").content))
        return z.read("doc.kml").decode()
    k = kml()
    assert "6. TEST → XXSM (25 nm, ~12 min)" in k and "12.490000,41.890000,0" in k
    assert "<Folder><name>Points of interest</name><Placemark><name>Colosseo</name><description>Leg 6</description>" in k
    env.put("/api/config/general", json={"language": "it"})
    k = kml()
    assert "<name>Tratte</name>" in k and "<name>Punti di interesse</name>" in k and "<description>Tratta 6</description>" in k


def test_old_tour_csv_still_read(env, tmp_path):  # noqa: F811
    """Data folders from before P6d kept tour/tour.csv (moved into tours/ by P6c-0, see test_p6c_tours)."""
    env.post("/api/tour/import", content=TOUR_IT.encode())
    tour = env.app.state.tours.active()
    tour.legs_path.unlink()
    tour.csv_path.write_text(TOUR_IT, encoding="utf-8")
    assert env.get("/api/tour").json()["count"] == 6
    env.post("/api/tour/import", content=TOUR_IT.encode())
    assert tour.legs_path.is_file() and not tour.csv_path.exists()


def test_tour_map_for_the_tablet(env):  # noqa: F811
    env.post("/api/tour/import", content=TOUR_IT.encode())
    env.post("/api/tour/details", content=make_xlsx([HDR[:10], [6, None, "TEST", "XXSM", "", "Colosseo", "COLOS: 41.89, 12.49",
                                                                 25, 12, 3500]]))
    legs = env.get("/api/tour/map").json()
    assert [(x["n"], x["st"]) for x in legs] == [("6", "todo")]          # the only leg whose airports are both known
    assert legs[0]["pts"] == [[41.8, 12.59], [41.89, 12.49], [41.9, 12.7]]
