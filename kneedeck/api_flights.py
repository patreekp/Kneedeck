"""Flights view API: Planning (plans + next flight), Logbook (every flight of every source), links between them.

See modules/logbook/history.py for the rules that link a flight to its plan and to its tour leg.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from .modules.logbook.history import History, kd_flights, lnm_flights, merge, tour_links
from .modules.tour.core import OWN_ID
from .modules.tour.tours import logbook_reader
from .security import require_pin

router = APIRouter(prefix="/api/flights")


def _history(request: Request) -> History:
    st = request.app.state
    if getattr(st, "history", None) is None:
        st.history = History(st.settings.data_dir)
    return st.history


def _aliases(request: Request) -> dict:
    lnm = next((p for p in request.app.state.providers.active("navdata") if p.id == "lnm"), None)
    return getattr(lnm, "aliases", {}) if lnm else {}


def _all(request: Request, lnm: bool = True, kd: bool = True, do_merge: bool = True) -> tuple[list[dict], dict]:
    st = request.app.state
    lpath = logbook_reader(st.tours).logbook_path()
    a = lnm_flights(lpath) if lnm else []
    b = kd_flights(st.recorder) if kd else []
    flights = merge(a, b) if do_merge else sorted(a + b, key=lambda f: f["off"] or "")
    plans = st.plans.list()
    h = _history(request)
    h.link_plans(flights, plans)
    links = tour_links(st.tours, _aliases(request)) if st.modules.enabled("tour") else {}
    titles = {p["id"]: p for p in plans}
    for f in flights:
        f["leg"] = next((links[i] for i in f["ids"] if i in links), None)
        p = titles.get(f.get("plan") or "")
        f["plan_title"] = (p.get("title") or p.get("file")) if p else None
    avail = {"lnm": lpath is not None, "kd": bool(st.recorder.flights())}
    return flights, {"avail": avail, "plans": plans}


def _hours(f: dict) -> float:
    from .modules.logbook.history import _mins
    m = _mins(f.get("off") or "", f.get("on") or "")
    return m / 60 if m < 48 * 60 else 0.0


@router.get("/logbook")
def logbook(request: Request, lnm: bool = True, kd: bool = True, merged: bool = True) -> dict:
    flights, ctx = _all(request, lnm, kd, merged)
    st = request.app.state
    rec = st.recorder.status() if st.modules.enabled("logbook") else None
    return {"sources": ctx["avail"], "recording": rec, "live": st.modules.enabled("live"),
            "totals": {"flights": len(flights), "nm": round(sum(f.get("nm") or 0 for f in flights)),
                       "hours": round(sum(_hours(f) for f in flights), 1)},
            "flights": list(reversed(flights))}


@router.get("/plans")
def plans(request: Request) -> dict:
    """The plans with their flown state and tour leg, and the next flight (active plan, next leg of the active tour)."""
    flights, ctx = _all(request)
    st = request.app.state
    plans = ctx["plans"]
    status = _history(request).plan_status(flights, plans)
    keyed = {f["key"]: f for f in flights}
    nxt, legs = None, []
    tour = st.tours.active() if st.modules.enabled("tour") else None
    if tour is not None:
        legs = tour.legs(_aliases(request))
        n = next((x for x in legs if x["next"]), None)
        if n:
            nxt = {"tour": tour.id, "tour_name": tour.name, "n": n["n"], "dep": n["dep"], "arr": n["arr"],
                   "alts": n["alts"], "count": len(legs)}
    out = []
    for p in plans:
        s = status[p["id"]]
        leg = next((x for x in legs if x["dep"] == p["dep"] and x["arr"] == p["arr"]), None)
        last = keyed.get(s["flights"][-1]) if s["flights"] else None
        out.append({**p, "flown": s["flown"], "mark": s["mark"], "flown_on": s["last"],
                    "flights": s["flights"], "flight_ids": last["ids"] if last else [],
                    "leg": {"tour": tour.id, "tour_name": tour.name, "n": leg["n"], "status": leg["status"]} if leg else None})
    mode, active_id, _ = st.plans.active()
    return {"mode": mode, "active": active_id, "next_leg": nxt, "plans": out}


class Link(BaseModel):
    flight: str
    plan: str | None = None       # a plan id, "" = no plan, None = automatic


@router.put("/link", dependencies=[Depends(require_pin)])
def set_link(body: Link, request: Request) -> dict:
    if body.plan and request.app.state.plans.get(body.plan) is None:
        raise HTTPException(404, "plan not found")
    _history(request).set_link(body.flight, body.plan)
    return {"ok": True}


class Mark(BaseModel):
    plan: str
    state: str | None = None      # "flown" | "todo" | None (automatic)


@router.put("/mark", dependencies=[Depends(require_pin)])
def set_mark(body: Mark, request: Request) -> dict:
    if body.state not in (None, "flown", "todo"):
        raise HTTPException(422, "state: flown, todo or null")
    _history(request).set_mark(body.plan, body.state)
    return {"ok": True}


@router.get("/track")
def track(request: Request, key: str) -> dict:
    """A flight of the logbook for "View on the map": its tracks (each source) and the waypoints of its plan."""
    flights, _ = _all(request)
    f = next((x for x in flights if x["key"] == key or key in x["key"].split("+")), None)
    if f is None:
        raise HTTPException(404, "flight not found")
    st = request.app.state
    reader = logbook_reader(st.tours)
    from .api_tour import thin
    tracks = []
    for i in f["ids"]:
        pts = reader.track(i)
        if len(pts) >= 2:
            tracks.append({"label": (f["off"] or "")[:10], "src": "kd" if i >= OWN_ID else "lnm", "pts": thin(pts)})
    plan = st.plans.get(f["plan"]) if f.get("plan") else None
    wpts = [{"id": w["id"], "lat": w["lat"], "lon": w["lon"]} for w in (plan or {}).get("wpts") or []]
    return {"title": f"{(f['off'] or '')[:10]} {f['dep']} → {f['arr']}", "wpts": wpts, "tracks": tracks}
