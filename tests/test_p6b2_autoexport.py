import os
import sqlite3
import zipfile

from test_p6a_tour import TOUR_IT, env  # noqa: F401 - the fixture is used by name


def _files(folder):
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


def test_off_until_a_folder_is_set(env, tmp_path):  # noqa: F811
    env.post("/api/tour/import", content=TOUR_IT.encode())
    ax = env.app.state.tour_export
    assert ax.run_once()["off"] is True
    mods = env.put("/api/config/modules/tour/options", json={"export_dir": str(tmp_path / "out")}).json()
    tour = next(m for m in mods if m["id"] == "tour")
    assert tour["options"] == {"export_dir": str(tmp_path / "out"), "progress": "lnm"}
    assert [f["key"] for f in tour["fields"]] == ["export_dir", "progress"]     # the name belongs to each tour (P6c-0)


def test_writes_the_three_files_like_the_old_efb(env, tmp_path):  # noqa: F811
    out = tmp_path / "out"
    env.post("/api/tour/import", content=TOUR_IT.encode())
    env.put("/api/tours/tour", json={"name": "World Tour"})
    env.put("/api/config/modules/tour/options", json={"export_dir": str(out)})
    st = env.app.state.tour_export.run_once()
    assert st["error"] is None and len(st["files"]) == 3
    assert _files(out) == ["Logbook/Logbook World Tour.kmz", "Logbook/logbook.csv", "Tour/World Tour.kmz"]
    assert (out / "Logbook" / "logbook.csv").read_bytes() == env.get("/api/tour/export/logbook.csv").content
    kml = zipfile.ZipFile(out / "Tour" / "World Tour.kmz").read("doc.kml").decode()
    assert "<name>World Tour</name>" in kml


def test_rewrites_only_when_something_changed(env, tmp_path, isolated_machine):  # noqa: F811
    out = tmp_path / "out"
    env.post("/api/tour/import", content=TOUR_IT.encode())
    env.put("/api/config/modules/tour/options", json={"export_dir": str(out)})
    ax = env.app.state.tour_export
    ax.run_once()
    csv_ = out / "Logbook" / "logbook.csv"
    os.utime(csv_, (1, 1))
    ax.run_once()
    assert csv_.stat().st_mtime == 1                          # nothing changed: not rewritten

    lb = isolated_machine / "ABarthel" / "little_navmap_db" / "little_navmap_logbook.sqlite"
    con = sqlite3.connect(lb)
    con.execute("insert into logbook (logbook_id, departure_ident, destination_ident, departure_time, distance_flown) "
                "values (3, 'DTTA', 'DTTF', '2026-11-24T10:00', 30)")
    con.commit()
    con.close()
    os.utime(lb, None)
    ax.run_once()
    assert csv_.stat().st_mtime > 1 and "DTTF" in csv_.read_text(encoding="utf-8")   # new flight: rewritten

    os.utime(csv_, (1, 1))
    env.put("/api/tour/decision/2", json={"choice": "repeat"})   # a decision changes the tour map
    ax.run_once()
    assert csv_.stat().st_mtime > 1


def test_error_is_reported_and_export_now(env, tmp_path):  # noqa: F811
    blocker = tmp_path / "file"
    blocker.write_text("x")
    env.post("/api/tour/import", content=TOUR_IT.encode())
    env.put("/api/config/modules/tour/options", json={"export_dir": str(blocker)})   # a file, not a folder
    st = env.post("/api/tour/autoexport").json()
    assert st["error"] and st["files"] == []
    assert env.get("/api/tour/autoexport").json()["error"] == st["error"]
    env.put("/api/config/modules/tour/options", json={"export_dir": str(tmp_path / "ok")})
    assert env.post("/api/tour/autoexport").json()["error"] is None


def test_background_thread_starts_with_the_app(env, tmp_path):  # noqa: F811
    import time

    from fastapi.testclient import TestClient

    out = tmp_path / "out"
    env.post("/api/tour/import", content=TOUR_IT.encode())
    env.put("/api/config/modules/tour/options", json={"export_dir": str(out)})
    with TestClient(env.app):              # runs the lifespan: starts the thread
        for _ in range(50):
            if (out / "Tour" / "Tour.kmz").is_file():
                break
            time.sleep(0.1)
    assert (out / "Tour" / "Tour.kmz").is_file()
