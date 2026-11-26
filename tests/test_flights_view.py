"""The Flights view: one logbook of every source, links flight -> plan -> tour leg, hand corrections."""

from conftest import PLN
from test_p6a_tour import TOUR_IT, env  # noqa: F401 - the fixture is used by name

from kneedeck.modules.logbook.history import History, merge


def F(key, dep, arr, off, **kw):
    src = key.split(":")[0]
    return {"key": key, "src": [src], "id": int(key.split(":")[1]), "ids": [int(key.split(":")[1])], "dep": dep, "arr": arr,
            "off": off, "on": "", "aircraft": "", "reg": "", "nm": 0, "plan_file": "", "dep_name": "", "arr_name": "",
            "track": False, **kw}


def test_merge_same_flight_of_both_sources():
    lnm = [F("lnm:41", "DABC", "DTTA", "2026-11-24T21:10:45Z", plan_file="x.lnmpln", reg="I-TBM"),
           F("lnm:40", "DAAG", "DABC", "2026-11-22T18:20:00Z")]
    kd = [F("kd:1", "DABC", "DTTA", "2026-11-24T21:10:44Z", rec_plan="local:a")]
    rows = merge(lnm, kd)
    assert [r["key"] for r in rows] == ["lnm:40", "kd:1+lnm:41"]
    m = rows[1]
    assert m["src"] == ["lnm", "kd"] and m["plan_file"] == "x.lnmpln" and m["rec_plan"] == "local:a" and m["reg"] == "I-TBM"
    assert len(merge(lnm, [F("kd:2", "DABC", "DTTA", "2026-11-24T23:00:00Z")])) == 3       # 2 h apart: two flights


def test_plan_link_rules(tmp_path):
    h = History(tmp_path)
    plans = [{"id": "folder:Africa/DABC-DTTA.lnmpln", "file": "Africa/DABC-DTTA.lnmpln", "dep": "DABC", "arr": "DTTA", "mtime": 1795000000},
             {"id": "local:old.pln", "file": "old.pln", "dep": "DABC", "arr": "DTTA", "mtime": 1790000000},
             {"id": "local:new.pln", "file": "new.pln", "dep": "DABC", "arr": "DTTA", "mtime": 1799999999},
             {"id": "local:rec.pln", "file": "rec.pln", "dep": "XXXX", "arr": "YYYY", "mtime": 1}]
    fl = [F("lnm:1", "DABC", "DTTA", "2026-11-24T21:00:00Z", plan_file="DABC-DTTA.lnmpln"),   # source hint (file name)
          F("lnm:2", "DABC", "DTTA", "2026-11-24T21:00:00Z"),                                  # route: newest saved before
          F("kd:3", "DABC", "DTTA", "2026-11-24T21:00:00Z", rec_plan="local:rec.pln"),             # recorded by Kneedeck
          F("lnm:4", "DABC", "DTTA", "2020-01-01T00:00:00Z"),                                  # before any plan: none
          F("lnm:5", "DABC", "DTTA", "2026-11-24T21:00:00Z", plan_file="gone.pln")]            # unknown file: route
    h.link_plans(fl, plans)
    assert [(f["plan"], f["plan_how"]) for f in fl] == [
        ("folder:Africa/DABC-DTTA.lnmpln", "source"), ("folder:Africa/DABC-DTTA.lnmpln", "route"),
        ("local:rec.pln", "recorded"), (None, None), ("folder:Africa/DABC-DTTA.lnmpln", "route")]
    h.set_link("lnm:2", "local:old.pln")                 # by hand wins
    h.set_link("lnm:5", "")                              # "no plan"
    h.link_plans(fl, plans)
    assert (fl[1]["plan"], fl[1]["plan_how"]) == ("local:old.pln", "hand") and (fl[4]["plan"], fl[4]["plan_how"]) == (None, "hand")
    st = h.plan_status(fl, plans)
    assert st["local:old.pln"]["flown"] and st["local:old.pln"]["last"] == "2026-11-24" and not st["local:new.pln"]["flown"]
    h.set_mark("local:new.pln", "flown")
    h.set_mark("local:old.pln", "todo")
    st = h.plan_status(fl, plans)
    assert st["local:new.pln"]["flown"] and not st["local:old.pln"]["flown"]
    h.set_link("lnm:2", None)                            # back to automatic
    h.link_plans(fl, plans)
    assert fl[1]["plan_how"] == "route"


def test_flights_api(env):  # noqa: F811
    env.post("/api/tour/import", content=TOUR_IT.encode())
    lb = env.get("/api/flights/logbook").json()
    assert lb["sources"] == {"lnm": True, "kd": False} and lb["totals"]["flights"] == 2
    first = lb["flights"][-1]                             # newest first
    assert (first["dep"], first["arr"], first["leg"]["n"], first["leg"]["tour"]) == ("LIRA", "TEST", "1", "tour")
    assert lb["flights"][0]["leg"]["elsewhere"] is True   # LIBP -> XXSM: leg 3, landed elsewhere
    assert env.get("/api/flights/logbook?lnm=false").json()["flights"] == []

    env.post("/api/plans/upload?name=dtta-lira.pln&activate=false", content=PLN)
    p = env.get("/api/flights/plans").json()
    assert p["next_leg"]["n"] == "3"
    plan = next(x for x in p["plans"] if x["dep"] == "DTTA")
    assert plan["flown"] is False and plan["leg"] is None
    assert env.put("/api/flights/mark", json={"plan": plan["id"], "state": "flown"}).json()["ok"]
    assert next(x for x in env.get("/api/flights/plans").json()["plans"] if x["id"] == plan["id"])["flown"] is True
    assert env.put("/api/flights/link", json={"flight": first["key"], "plan": plan["id"]}).json()["ok"]
    row = env.get("/api/flights/logbook").json()["flights"][-1]
    assert row["plan"] == plan["id"] and row["plan_how"] == "hand" and row["plan_title"]
    assert env.put("/api/flights/link", json={"flight": first["key"], "plan": "local:nope"}).status_code == 404
    assert env.put("/api/flights/mark", json={"plan": plan["id"], "state": "maybe"}).status_code == 422
