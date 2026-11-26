"""P7b: checklist draft from a PDF. The PDFs are written by hand here (standard fonts, no extra package)."""

from fastapi.testclient import TestClient

from kneedeck.app import create_app
from kneedeck.config import load_settings
from kneedeck.modules.checklists.pdf_import import ImportFailed, import_pdf, stats

FONTS = {"R": "Helvetica", "B": "Helvetica-Bold", "I": "Helvetica-Oblique"}


def make_pdf(path, pages, w=413.86, h=586.77):
    """pages: [[(x, top, size, font R/B/I, text, white?), ...], ...]; right-aligned when x < 0 (x = -right edge)."""
    objs = []

    def add(b):
        objs.append(b)
        return len(objs)

    fonts = {k: add(f"<< /Type /Font /Subtype /Type1 /BaseFont /{v} /Encoding /WinAnsiEncoding >>".encode())
             for k, v in FONTS.items()}
    res = "<< /Font << " + " ".join(f"/F{k} {n} 0 R" for k, n in fonts.items()) + " >> >>"
    page_ids = []
    pages_id = len(objs) + 1 + 2 * len(pages)
    for spans in pages:
        ops = []
        for x, top, size, f, text, white in spans:
            if x < 0:   # right edge given: Helvetica is ~0.55 em wide on average
                x = -x - len(text) * size * 0.55
            t = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            ops.append(f"BT {'1 1 1' if white else '0 0 0'} rg /F{f} {size} Tf {x:.2f} {h - top - size * 0.8:.2f} Td ({t}) Tj ET")
        stream = "\n".join(ops).encode("latin-1")
        c = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        page_ids.append(add(f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 {w} {h}] /Contents {c} 0 R /Resources {res} >>".encode()))
    assert add(f"<< /Type /Pages /Kids [{' '.join(f'{i} 0 R' for i in page_ids)}] /Count {len(page_ids)} >>".encode()) == pages_id
    cat = add(f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode())
    out, offs = bytearray(b"%PDF-1.4\n"), []
    for i, b in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n".encode() + b + b"\nendobj\n"
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root {cat} 0 R >>\nstartxref\n{x}\n%%EOF\n".encode()
    path.write_bytes(bytes(out))
    return path


def a5_banded(path):
    """Like the user's compact A5 checklists: running header/footer, white headings on dark bands."""
    def page(n, body):
        return [(37, 27, 9.5, "B", "MY TWIN", False), (37, 566, 6.5, "R", "Rev. 1", False),
                (372, 566, 8, "B", f"{n} / 3", False), *body]
    return make_pdf(path, [
        page(1, [(172, 40, 8.5, "B", "LIMITS", True),
                 (37, 60, 8.5, "R", "Max. Takeoff Weight", False), (-391, 60, 8.5, "R", "7.000 lbs", False)]),
        page(2, [(140, 40, 10, "B", "NORMAL PROCEDURES", False),
                 (172, 60, 8.5, "B", "BEFORE START", True),
                 (37, 80, 8.5, "R", "Battery", False), (-391, 80, 8.5, "R", "ON", False),
                 (48, 92, 8.5, "B", "- Starter", False), (-391, 92, 8.5, "B", "ENGAGE", False),
                 (37, 104, 8.5, "I", "Wait for the oil pressure", False),
                 (37, 116, 8.5, "R", "- Check the flaps", False),
                 (150, 128, 8.5, "B", "COCKPIT", False)]),
        page(3, [(150, 40, 8.5, "B", "BEFORE START (CONT.)", True),
                 (37, 60, 8.5, "R", "Beacon", False), (-391, 60, 8.5, "R", "ON", False)]),
    ])


def test_banded_a5_layout(tmp_path):
    doc = import_pdf(a5_banded(tmp_path / "twin.pdf"), "Twin")
    assert doc["aircraft"] == "Twin"
    info, normal = doc["chapters"]
    assert info == {"title": "Info", "info": True, "sections": [{"title": "LIMITS", "items": [
        {"k": "info", "t": "Max. Takeoff Weight", "v": "7.000 lbs", "ind": 0, "imp": False}]}]}
    assert normal["title"] == "Normal Procedures" and [s["title"] for s in normal["sections"]] == ["BEFORE START"]
    assert normal["sections"][0]["items"] == [
        {"k": "item", "t": "Battery", "v": "ON", "ind": 0, "imp": False},
        {"k": "item", "t": "- Starter", "v": "ENGAGE", "ind": 1, "imp": True},
        {"k": "note", "t": "Wait for the oil pressure"},
        {"k": "item", "t": "Check the flaps", "v": "", "ind": 0, "imp": False},
        {"k": "sub", "t": "COCKPIT"},
        {"k": "item", "t": "Beacon", "v": "ON", "ind": 0, "imp": False},     # "(CONT.)" continues the section
    ]
    assert stats(doc) == {"chapters": 2, "sections": 2, "lines": 7, "items": 4}
    # pages before the one asked for are skipped
    assert [c["title"] for c in import_pdf(tmp_path / "twin.pdf", "Twin", first_page=2)["chapters"]] == ["Normal Procedures"]


def test_plain_a4_with_dot_leaders(tmp_path):
    p = make_pdf(tmp_path / "plain.pdf", [[
        (200, 60, 14, "B", "NORMAL PROCEDURES", False),
        (50, 100, 10, "B", "BEFORE START", False),
        (50, 120, 10, "R", "Parking brake .......... SET", False),
        (50, 135, 10, "R", "Fuel selector . . . . . BOTH", False),
        (50, 160, 10, "B", "AFTER START", False),
        (50, 180, 10, "R", "Oil pressure ..... CHECK", False),
    ]], w=595, h=842)
    doc = import_pdf(p, "Plain")
    assert doc["chapters"] == [{"title": "Normal Procedures", "sections": [
        {"title": "BEFORE START", "items": [
            {"k": "item", "t": "Parking brake", "v": "SET", "ind": 0, "imp": False},
            {"k": "item", "t": "Fuel selector", "v": "BOTH", "ind": 0, "imp": False}]},
        {"title": "AFTER START", "items": [{"k": "item", "t": "Oil pressure", "v": "CHECK", "ind": 0, "imp": False}]}]}]


def test_unreadable_inputs(tmp_path):
    empty = make_pdf(tmp_path / "scan.pdf", [[]])
    try:
        import_pdf(empty, "X")
        raise AssertionError("no error")
    except ImportFailed as e:
        assert "scanned" in str(e)
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"%PDF-1.4 garbage")
    try:
        import_pdf(bad, "X")
        raise AssertionError("no error")
    except ImportFailed:
        pass


def test_import_endpoint(tmp_path):
    c = TestClient(create_app(load_settings(data_dir=tmp_path / "data")))
    pdf = a5_banded(tmp_path / "twin.pdf").read_bytes()
    r = c.post("/api/checklists/import?aircraft=My Twin&filename=Twin checklist.pdf", content=pdf)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["id"] == "my-twin" and j["source"] == "Twin checklist.pdf" and j["items"] == 4
    d = c.get("/api/checklist/my-twin").json()
    assert d["aircraft"] == "My Twin" and d["source"] == "Twin checklist.pdf" and len(d["chapters"]) == 2
    assert c.get("/api/checklist/my-twin/source").content == pdf
    # same file name again: the first PDF is kept, the new one gets another name
    j2 = c.post("/api/checklists/import?aircraft=My Twin&filename=Twin checklist.pdf&first_page=2", content=pdf).json()
    assert j2["id"] == "my-twin-2" and j2["source"] == "Twin checklist (2).pdf" and j2["chapters"] == 1
    assert c.post("/api/checklists/import?aircraft=X&filename=x.pdf", content=b"hello").status_code == 422
    assert c.post("/api/checklists/import?aircraft=X&filename=x.txt", content=pdf).status_code == 422
    r = c.post("/api/checklists/import?aircraft=X&filename=x.pdf", content=make_pdf(tmp_path / "e.pdf", [[]]).read_bytes())
    assert r.status_code == 422 and "scanned" in r.json()["detail"]
    left = sorted(p.name for p in (tmp_path / "data" / "content" / "checklists").iterdir())
    assert left == ["Twin checklist (2).pdf", "Twin checklist.pdf", "my-twin-2.json", "my-twin.json"]   # no temp files
