import io
import json
import zipfile
from pathlib import Path

import pytest
from test_p6a_tour import env  # noqa: F401 - the fixture is used by name

from kneedeck.agent import amdbgen
from kneedeck.agent.charts import ChartWorker
from kneedeck.agent.core import AgentError


def fake_amdbgen(apps=("ILS Z RWY 16", "VOR RWY 34"), known=("LIRA", "TEST", "XXSM")):
    """Stands in for amdbgen.exe: writes the files a real run would."""
    calls = []

    def run(args, timeout):
        calls.append(args[:2])
        cmd, ident = args[0], args[1]
        if ident not in known:
            return 1, "error: airport UNKN not found"
        if cmd == "build":
            d = Path(args[args.index("--out") + 1]) / ident
            d.mkdir(parents=True, exist_ok=True)
            (d / "manifest.json").write_text(json.dumps({"icao": ident, "name": ident, "bbox": [12.5, 41.7, 12.7, 41.9]}))
            (d / "runwayelement.geojson").write_text('{"type":"FeatureCollection","features":[]}')
            (d / "runwayelement.pbf").write_bytes(b"x")
            return 0, ""
        if cmd == "approach-chart" and "--list" in args:
            return 0, "".join(f"  --approach A{i} {n}   12 legs\n" for i, n in enumerate(apps))
        Path(args[args.index("--out") + 1]).write_bytes(b"%PDF-1.4 fake")
        return 0, ""
    run.calls = calls
    return run


def test_generate_pack_unpack(tmp_path):
    work = tmp_path / "work"
    run = fake_amdbgen()
    r = amdbgen.generate(Path("amdbgen.exe"), work, "lira", runner=run)
    assert (r["made"], r["failed"], r["nodata"]) == (3, 0, False)
    assert sorted(p.name for p in (work / "carte" / "LIRA").iterdir()) == \
        ["LIRA-ADC.pdf", "LIRA-APP-ILS_Z_RWY_16.pdf", "LIRA-APP-VOR_RWY_34.pdf"]
    r = amdbgen.generate(Path("amdbgen.exe"), work, "LIRA", runner=run)          # second run: nothing new
    assert r["made"] == 0 and ["chart", "LIRA"] not in run.calls[4:]

    data = amdbgen.pack(work, "LIRA", skip={"LIRA-APP-VOR_RWY_34.pdf"})          # the server has that one
    names = sorted(zipfile.ZipFile(io.BytesIO(data)).namelist())
    assert names == ["build/manifest.json", "build/runwayelement.geojson", "carte/LIRA-ADC.pdf", "carte/LIRA-APP-ILS_Z_RWY_16.pdf"]
    got = amdbgen.unpack(data, tmp_path / "srv", "LIRA")
    assert got == {"pdfs": 2, "layout": 2} and (tmp_path / "srv" / "build" / "LIRA" / "manifest.json").is_file()

    assert amdbgen.generate(Path("x"), work, "UNKN", runner=run)["nodata"] is True


def test_unpack_refuses_odd_names(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("carte/../../evil.pdf", b"x")
        z.writestr("../evil.pdf", b"x")
        z.writestr("carte/ok.pdf", b"x")
        z.writestr("build/run.exe", b"x")
    assert amdbgen.unpack(buf.getvalue(), tmp_path, "LIRA") == {"pdfs": 1, "layout": 0}
    assert sorted(str(p.relative_to(tmp_path)).replace("\\", "/") for p in tmp_path.rglob("*") if p.is_file()) == ["carte/LIRA/ok.pdf"]
    with pytest.raises(amdbgen.AmdbgenError):
        amdbgen.unpack(buf.getvalue(), tmp_path, "../x")


class ClientAgent:
    """The agent's HTTP calls, answered by the test server."""
    def __init__(self, client):
        self.c = client

    def _request(self, method, path, data=None, headers=None, timeout=30):
        r = self.c.request(method, "/" + path, content=data, headers=headers or {})
        if r.status_code >= 400:
            raise AgentError(r.text, r.status_code)
        return r.json() if r.content else None


def test_plan_queues_missing_charts_and_the_agent_makes_them(env, tmp_path, monkeypatch):  # noqa: F811
    work = tmp_path / "simpc"
    run = fake_amdbgen()
    real = amdbgen.generate
    monkeypatch.setattr(amdbgen, "generate", lambda *a, **k: real(*a, **k, runner=run))
    monkeypatch.setattr(amdbgen, "find_exe", lambda c=None: Path("amdbgen.exe"))
    env.put("/api/config/providers/charts", json=[
        {"id": "folders", "enabled": True, "options": {}},
        {"id": "amdbgen", "enabled": True, "options": {"mode": "agent", "work": str(work)}}])

    assert env.post("/api/plans/manual", json={"dep": "TEST", "arr": "XXSM"}).status_code == 200
    p = env.get("/api/plan").json()                               # no charts: both airports queued by themselves
    assert {k: j["state"] for k, j in p["chartjobs"].items()} == {"TEST": "queued", "XXSM": "queued"}

    w = ChartWorker(ClientAgent(env))
    assert w.step() and w.step() and not w.step() and w.state == "idle"
    jobs = env.get("/api/chartjobs").json()
    assert jobs["TEST"]["state"] == "done" and jobs["TEST"]["made"] == 3 and jobs["TEST"]["pdfs"] == 3
    ch = env.get("/api/charts/TEST").json()
    assert [c["kind"] for c in ch] == ["diagram", "approach", "approach"] and all(c["source"] == "amdbgen" for c in ch)
    assert env.get(ch[0]["url"]).content == b"%PDF-1.4 fake"
    assert env.get("/api/layout/TEST").status_code == 200        # layout data came along

    assert env.get("/api/plan").json()["chartjobs"]["TEST"]["state"] == "done"   # charts there: not queued again
    assert env.post("/api/chartjobs", json={"icaos": ["TEST"], "only_missing": True}).json() == {}
    assert env.post("/api/chartjobs", json={"icaos": ["TEST", "UNKN", "bad code!"]}).json() == {"TEST": "queued", "UNKN": "queued"}
    assert w.step() and w.step()
    jobs = env.get("/api/chartjobs").json()
    assert jobs["TEST"]["state"] == "done" and jobs["TEST"]["made"] == 0 and jobs["UNKN"]["state"] == "nodata"
    assert jobs["TEST"]["layout"] == 0                           # the server had the layout already: not sent again


def test_auto_off_and_no_source(env):  # noqa: F811
    env.put("/api/config/providers/charts", json=[{"id": "folders", "enabled": True, "options": {}},
                                                  {"id": "amdbgen", "enabled": True, "options": {"auto": False}}])
    env.post("/api/plans/manual", json={"dep": "TEST", "arr": "XXSM"})
    assert env.get("/api/plan").json()["chartjobs"] == {}              # automatic off: nothing queued
    assert env.post("/api/chartjobs", json={"icaos": ["TEST"]}).json() == {"TEST": "queued"}   # the button still works
    env.put("/api/config/providers/charts", json=[{"id": "folders", "enabled": True, "options": {}},
                                                  {"id": "amdbgen", "enabled": False, "options": {}}])
    assert env.post("/api/chartjobs", json={"icaos": ["TEST"]}).status_code == 409
    assert env.post("/api/chartjobs/claim", json={}).json() == {}
