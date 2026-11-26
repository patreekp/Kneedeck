"""Tour module API: several tours (P6c-0), legs with progress, imports, decisions, "fly this leg".

/api/tour...   the active tour, or another one with ?tour=<id>
/api/tours...  the list of tours: create (file(s) or logbook), activate / pause, rename, delete
"""

from __future__ import annotations

import base64
import binascii
import os
import re
import shutil

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from .core.plan import PlanError, parse_plan
from .modules.tour import autoexport, importers
from .modules.tour.core import OWN_ID, Tour, TourError
from .modules.tour.tours import Tours, logbook_reader
from .providers.plans.local import _SAFE
from .security import require_pin

router = APIRouter(prefix="/api")
MAX_UPLOAD = 25_000_000


def _tours(request: Request) -> Tours:
    if not request.app.state.modules.enabled("tour"):
        raise HTTPException(404, "the Tour module is switched off")
    return request.app.state.tours


def _pick(request: Request) -> Tour | None:
    """?tour=<id>, else the active tour (None when there is none)."""
    tours = _tours(request)
    tid = request.query_params.get("tour")
    if tid:
        t = tours.get(tid)
        if t is None:
            raise HTTPException(404, "tour not found")
        return t
    return tours.active()


def _tour(request: Request) -> Tour:
    t = _pick(request)
    if t is None:
        raise HTTPException(409, "no active tour")
    return t


def _aliases(request: Request) -> dict:
    lnm = next((p for p in request.app.state.providers.active("navdata") if p.id == "lnm"), None)
    return getattr(lnm, "aliases", {}) if lnm else {}


def airport_fn(request: Request):
    nav = request.app.state.navdata
    return lambda code: nav.pm.first("navdata", "airport", code)


def nearest_fn(request: Request):
    from .app import _nearest_airport
    def near(lat: float, lon: float) -> str | None:
        a = _nearest_airport(request.app, lat, lon, importers.NEAR_NM)
        return a["icao"] if a else None
    return near


def _summary(tours: Tours, request: Request) -> list[dict]:
    out = []
    al = _aliases(request)
    for x in tours.list():
        legs = tours.get(x["id"]).legs(al)
        flown = sum(1 for leg in legs if leg["status"] == "flown")
        out.append({**x, "count": len(legs), "flown": flown, "done": bool(legs) and flown == len(legs)})
    return out


# ------------------------------------------------------------------------------------- one tour
@router.get("/tour")
def legs(request: Request) -> dict:
    tours = _tours(request)
    tour = _pick(request)
    summary = _summary(tours, request)
    if tour is None:
        return {"exists": False, "tour": None, "tours": summary, "logbook": logbook_reader(tours).has_progress(),
                "count": 0, "flown": 0, "next": None, "legs": []}
    al = _aliases(request)
    legs = tour.legs(al)
    nav = request.app.state.navdata
    names: dict[str, str] = {}
    saved: dict[tuple, dict] = {}                 # newest saved plan of each route, for the link to Planning
    for p in request.app.state.plans.list():
        k = (p["dep"], p["arr"])
        if k not in saved or (p.get("mtime") or 0) > (saved[k].get("mtime") or 0):
            saved[k] = p
    for leg in legs:
        p = saved.get((leg["dep"], leg["arr"])) or saved.get((al.get(leg["dep"], leg["dep"]), al.get(leg["arr"], leg["arr"])))
        leg["plan_id"] = p["id"] if p else None
    for leg in legs:
        for code in (leg["dep"], leg["arr"]):
            if code not in names:
                a = nav.pm.first("navdata", "airport", code)
                names[code] = (a or {}).get("name", "")
        leg["dep_name"], leg["arr_name"] = names[leg["dep"]], names[leg["arr"]]
    flown = sum(1 for leg in legs if leg["status"] == "flown")
    return {"exists": tour.exists(), "tour": next(x for x in summary if x["id"] == tour.id), "tours": summary,
            "logbook": tour.has_progress(), "count": len(legs), "flown": flown,
            "next": next((leg["n"] for leg in legs if leg["next"]), None), "legs": legs}


async def _upload(request: Request) -> bytes:
    data = await request.body()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "file too large")
    return data


def _store_plans(tour: Tour, keep: list[tuple[str, bytes]]) -> None:
    d = tour.dir / "plans"
    if d.is_dir():
        old = tour.dir / "plans.bak"
        if old.exists():
            shutil.rmtree(old)
        os.replace(d, old)
    if keep:
        d.mkdir(parents=True)
        for name, data in keep:
            (d / name).write_bytes(data)


def _parse(request: Request, files: list[tuple[str, bytes]]) -> tuple[str, list[dict], list]:
    try:
        return importers.parse_files(files, airport_fn(request), nearest_fn(request))
    except TourError as e:
        raise HTTPException(422, str(e)) from e


@router.post("/tour/import", dependencies=[Depends(require_pin)])
async def import_raw(request: Request, name: str = "tour.csv") -> dict:
    """One file in the body (CSV, .xlsx, .kmz/.kml, .pln/.lnmpln or a .zip of plans): replaces the legs of the
    chosen tour (?tour=, else the active one). With no tour at all, it makes the first one (counting every flight
    made before, like earlier versions)."""
    tours = _tours(request)
    data = await _upload(request)
    kind, legs, keep = _parse(request, [(name, data)])
    tour = _pick(request)
    if tour is None:
        if tours.list():
            raise HTTPException(409, "no active tour: choose one, or create a new tour")
        tid = tours.create("Tour", legs, activate=True, since="all", origin={"kind": kind, "file": name})
        tour = tours.get(tid)
    else:
        tour.set_legs(legs)
    _store_plans(tour, keep)
    request.app.state.tour_export.kick()
    return {"legs": len(legs), "kind": kind, "tour": tour.id}


@router.post("/tour/details", dependencies=[Depends(require_pin)])
async def import_details(request: Request) -> dict:
    """Leg details (waypoints, points of interest, nm, minutes, altitude) matched by leg number (P6d)."""
    tour = _tour(request)
    if not tour.exists():
        raise HTTPException(409, "import the tour first")
    data = await _upload(request)
    try:
        r = tour.import_details(data)
    except TourError as e:
        raise HTTPException(422, str(e)) from e
    request.app.state.tour_export.kick()
    return r


class Decision(BaseModel):
    choice: str | None = None     # "flown" | "repeat" | None (undecided)


@router.put("/tour/decision/{flight_id}")
def decision(flight_id: int, body: Decision, request: Request) -> dict:
    _tour(request).set_decision(flight_id, body.choice)
    request.app.state.tour_export.kick()
    return {"ok": True}


def _leg(request: Request, tour: Tour, n: str) -> dict:
    leg = next((x for x in tour.legs(_aliases(request)) if x["n"] == n), None)
    if leg is None:
        raise HTTPException(404, "leg not found")
    return leg


def _tour_plan(tour: Tour, leg: dict) -> tuple[str, bytes] | None:
    """The plan file of the leg when the tour was made from plans (P6c-2)."""
    f = leg.get("plan")
    p = (tour.dir / "plans" / f) if f else None
    return (f, p.read_bytes()) if p and p.parent == tour.dir / "plans" and p.is_file() else None


@router.post("/tour/fly/{n}")
def fly(n: str, request: Request) -> dict:
    """Make this leg the active plan: the tour's own plan file, else the newest saved plan dep -> arr, else a direct plan."""
    tour = _tour(request)
    leg = _leg(request, tour, n)
    plans = request.app.state.plans
    local = plans.provider("local")
    own = _tour_plan(tour, leg)
    if own and local is not None:
        name = f"{tour.id} {own[0]}"
        key = _SAFE.sub("_", name).strip(" ._")
        if local.get(key) is None:
            try:
                key, _ = local.add_upload(name, own[1])
            except PlanError as e:
                raise HTTPException(422, str(e)) from e
        plans.set_active(f"local:{key}")
        return {"id": f"local:{key}", "source": "tour plan"}
    al = _aliases(request)
    for s in plans.list():
        if s["dep"] in (leg["dep"], al.get(leg["dep"])) and s["arr"] in (leg["arr"], al.get(leg["arr"])):
            plans.set_active(s["id"])
            return {"id": s["id"], "source": "plan file"}
    if local is None:
        raise HTTPException(409, "no saved plan for this leg and local plans are switched off")
    try:
        plan = plans.build_manual(leg["dep"], leg["arr"], "", 0, "VFR", leg["alts"])
        key = local.add_manual(plan)
    except PlanError as e:
        raise HTTPException(422, str(e)) from e
    plans.set_active(f"local:{key}")
    return {"id": f"local:{key}", "source": "direct"}


def thin(pts: list, most: int = 1500) -> list:
    """At most `most` points, first and last kept: enough for a line on the tablet."""
    if len(pts) <= most:
        return pts
    step = len(pts) / (most - 1)
    return [pts[int(i * step)] for i in range(most - 1)] + [pts[-1]]


@router.get("/tour/leg/{n}/show")
def leg_show(n: str, request: Request) -> dict:
    """A leg for "View on the map": the waypoints (tour plan, saved plan, else airports + detail waypoints) and the
    flown tracks of this tour."""
    tour = _tour(request)
    al = _aliases(request)
    leg = _leg(request, tour, n)
    plans = request.app.state.plans
    saved = next((s for s in plans.list() if s["dep"] in (leg["dep"], al.get(leg["dep"]))
                  and s["arr"] in (leg["arr"], al.get(leg["arr"]))), None)
    own = _tour_plan(tour, leg)
    plan = None
    if own:
        try:
            plan = parse_plan(own[0], own[1])
        except PlanError:
            plan = None
    if plan is None and saved:
        plan = plans.get(saved["id"])
    if plan and plan.get("wpts"):
        wpts = [{"id": w["id"], "lat": w["lat"], "lon": w["lon"]} for w in plan["wpts"]]
    else:
        air = airport_fn(request)
        ends = [(c, air(c)) for c in (leg["dep"], leg["arr"])]
        mid = [{"id": w.get("id", ""), "lat": w["lat"], "lon": w["lon"]} for w in leg.get("wpts") or []]
        wpts = [{"id": c, "lat": a["lat"], "lon": a["lon"]} for c, a in ends[:1] if a and a.get("lat") is not None] + mid + \
               [{"id": c, "lat": a["lat"], "lon": a["lon"]} for c, a in ends[1:] if a and a.get("lat") is not None]

    def same(code: str, ident: str) -> bool:
        return ident in (code, al.get(code, code))

    flights = [f for f in tour.all_flights() if same(leg["dep"], f["dep"]) and same(leg["arr"], f["arr"])]
    ids = {f["id"] for f in flights}
    flights += [f for f in leg["other"] if f.get("decision") == "flown" and f["id"] not in ids]   # landed elsewhere, counted
    tracks = [{"label": f["date"], "src": "kd" if f["id"] >= OWN_ID else "lnm", "pts": thin(pts)}
              for f in flights if len(pts := tour.track(f["id"])) >= 2]
    return {"title": f"{leg['n']}. {leg['dep']} → {leg['arr']}", "wpts": wpts, "tracks": tracks,
            "plan": saved["id"] if saved else None}


@router.get("/tour/map")
def tour_map(request: Request) -> list[dict]:
    """Every leg of the active tour as a line for the tablet's map: status and points (airports + detail waypoints)."""
    tour = _pick(request)
    if tour is None:
        return []
    air = airport_fn(request)
    pos: dict = {}
    out = []
    for leg in tour.legs(_aliases(request)):
        for code in (leg["dep"], leg["arr"]):
            if code not in pos:
                a = air(code)
                pos[code] = [a["lat"], a["lon"]] if a and a.get("lat") is not None else None
        if not pos[leg["dep"]] or not pos[leg["arr"]]:
            continue
        st = "next" if leg["next"] else ("flown" if leg["status"] == "flown" else "todo")
        pts = [pos[leg["dep"]], *([w["lat"], w["lon"]] for w in leg.get("wpts") or []), pos[leg["arr"]]]
        out.append({"n": leg["n"], "dep": leg["dep"], "arr": leg["arr"], "st": st, "pts": pts})
    return out


EXPORTS = {"logbook.csv": "text/csv", "logbook.kmz": "application/vnd.google-earth.kmz",
           "tour.kmz": "application/vnd.google-earth.kmz"}


@router.get("/tour/export/{kind}")
def export(kind: str, request: Request) -> Response:
    """Google Earth files and the logbook backup, made on request (P6b)."""
    if kind not in EXPORTS:
        raise HTTPException(404, "unknown export")
    tour = _tour(request)
    if kind != "tour.kmz" and not tour.has_progress():
        raise HTTPException(409, "no logbook found (Little Navmap, or Kneedeck's own)")
    data = autoexport.files(tour, tour.legs(_aliases(request)), airport_fn(request), tour.name,
                            request.app.state.settings.language)[kind]
    return Response(data, media_type=EXPORTS[kind], headers={"Content-Disposition": f'attachment; filename="{kind}"'})


@router.get("/tour/autoexport")
def autoexport_status(request: Request) -> dict:
    """P6b-2: last write of the tour files into the export folder."""
    return request.app.state.tour_export.status


@router.post("/tour/autoexport", dependencies=[Depends(require_pin)])
def autoexport_now(request: Request) -> dict:
    _tours(request)
    return request.app.state.tour_export.run_once(force=True)


# ------------------------------------------------------------------------------------ the list
@router.get("/tours")
def list_tours(request: Request) -> list[dict]:
    return _summary(_tours(request), request)


class UpFile(BaseModel):
    name: str
    data: str                 # base64


class NewTour(BaseModel):
    name: str = ""
    files: list[UpFile] = []
    activate: bool = True
    since: str | None = None  # count earlier flights: "all", "YYYY-MM-DD", or None (only from now)


def _files(body_files: list[UpFile]) -> list[tuple[str, bytes]]:
    out, size = [], 0
    for f in body_files:
        try:
            data = base64.b64decode(f.data, validate=True)
        except (binascii.Error, ValueError) as e:
            raise HTTPException(422, f"{f.name}: bad data") from e
        size += len(data)
        if size > MAX_UPLOAD:
            raise HTTPException(413, "files too large")
        out.append((f.name, data))
    return out


_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _since(v: str | None) -> str | None:
    if not v:
        return None
    if v == "all":
        return v
    if not _DATE.match(v):
        raise HTTPException(422, "since: all or YYYY-MM-DD")
    return v + "T00:00:00Z"


@router.post("/tours", dependencies=[Depends(require_pin)])
def new_tour(body: NewTour, request: Request) -> dict:
    """A new tour from one or more files (format recognised from the content)."""
    tours = _tours(request)
    files = _files(body.files)
    kind, legs, keep = _parse(request, files)
    tid = tours.create(body.name, legs, activate=body.activate, since=_since(body.since),
                       origin={"kind": kind, "file": files[0][0] if len(files) == 1 else f"{len(files)} files"})
    _store_plans(tours.get(tid), keep)
    request.app.state.tour_export.kick()
    return {"id": tid, "legs": len(legs), "kind": kind}


@router.post("/tours/{tid}/import", dependencies=[Depends(require_pin)])
def reimport(tid: str, body: NewTour, request: Request) -> dict:
    """Replace the legs of a tour (decisions and periods are kept; the old list stays as tour.json.bak)."""
    tours = _tours(request)
    tour = tours.get(tid)
    if tour is None:
        raise HTTPException(404, "tour not found")
    kind, legs, keep = _parse(request, _files(body.files))
    tour.set_legs(legs)
    _store_plans(tour, keep)
    request.app.state.tour_export.kick()
    return {"id": tid, "legs": len(legs), "kind": kind}


def _range(tours: Tours, start: str, end: str) -> tuple[list[dict], int]:
    """Flights between two dates (inclusive) that belong to no tour, and how many others there were."""
    if not (_DATE.match(start or "") and _DATE.match(end or "")):
        raise HTTPException(422, "dates: YYYY-MM-DD")
    allf = [f for f in logbook_reader(tours).logbook_flights() if start <= (f.get("t") or "")[:10] <= end]
    free = tours.free_flights(allf)
    return free, len(allf) - len(free)


@router.get("/tours/logbook")
def logbook_preview(request: Request, start: str, end: str) -> dict:
    tours = _tours(request)
    free, taken = _range(tours, start, end)
    return {"flights": len(free), "taken": taken,
            "first": free[0]["date"] if free else None, "last": free[-1]["date"] if free else None}


class FromLogbook(BaseModel):
    name: str
    start: str
    end: str
    activate: bool = True


@router.post("/tours/from-logbook", dependencies=[Depends(require_pin)])
def from_logbook(body: FromLogbook, request: Request) -> dict:
    """A tour made of the logbook flights between two dates that belong to no other tour: each flight is a leg,
    already flown (the tour claims those flights)."""
    tours = _tours(request)
    free, taken = _range(tours, body.start, body.end)
    try:
        legs = importers.from_flights(free)
    except TourError as e:
        raise HTTPException(422, str(e)) from e
    tid = tours.create(body.name, legs, activate=body.activate, claims=[f["id"] for f in free],
                       origin={"kind": "logbook", "file": f"{body.start} / {body.end}"})
    request.app.state.tour_export.kick()
    return {"id": tid, "legs": len(legs), "taken": taken}


class TourName(BaseModel):
    name: str


@router.put("/tours/{tid}", dependencies=[Depends(require_pin)])
def rename(tid: str, body: TourName, request: Request) -> dict:
    tours = _tours(request)
    if tours.get(tid) is None:
        raise HTTPException(404, "tour not found")
    tours.rename(tid, body.name)
    request.app.state.tour_export.kick()
    return {"ok": True}


@router.post("/tours/{tid}/activate", dependencies=[Depends(require_pin)])
def activate(tid: str, request: Request) -> dict:
    """Make a tour the active one (the current one is paused); "none" pauses every tour."""
    tours = _tours(request)
    try:
        tours.activate(None if tid == "none" else tid)
    except KeyError as e:
        raise HTTPException(404, "tour not found") from e
    request.app.state.tour_export.kick()
    return {"active": tours.active_id()}


@router.delete("/tours/{tid}", dependencies=[Depends(require_pin)])
def delete(tid: str, request: Request) -> dict:
    tours = _tours(request)
    if tours.get(tid) is None:
        raise HTTPException(404, "tour not found")
    tours.delete(tid)
    request.app.state.tour_export.kick()
    return {"ok": True}
