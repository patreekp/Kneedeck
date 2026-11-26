"""Flight plan API: list, active plan, upload, manual entry."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from .core.plan import MAX_PLAN_BYTES, PlanError
from .security import require_pin

router = APIRouter(prefix="/api")


def _plans(request: Request):
    return request.app.state.plans


def _local(request: Request):
    p = _plans(request).provider("local")
    if p is None:
        raise HTTPException(409, "local plans are switched off")
    return p


@router.get("/plans")
def list_plans(request: Request) -> list[dict]:
    return _plans(request).list()


@router.get("/plans/{plan_id:path}")
def get_plan(plan_id: str, request: Request) -> dict:
    p = _plans(request).get(plan_id)
    if p is None:
        raise HTTPException(404, "plan not found")
    return p


@router.get("/plan")
def active_plan(request: Request) -> dict:
    """The active plan with legs, airports (with their charts) and ATC sectors."""
    full = _plans(request).full()
    plan = full.get("plan")
    if plan:
        charts = request.app.state.charts
        codes = {"dep": plan["dep"], "arr": plan["arr"]}
        codes.update({f"alt{i}": c for i, c in enumerate(plan.get("alternates") or [], 1)})
        for k, code in codes.items():
            a = full["apts"].get(k)
            full["apts"][k] = dict(a or {"icao": code, "missing": True}, charts=charts.list(code))
        charts.request([c for k, c in codes.items() if not full["apts"][k]["charts"]], auto=True)   # P5: fetch missing
        jobs = charts.jobs.all()
        full["chartjobs"] = {c: jobs[c] for c in codes.values() if c in jobs}
    return full


class ActiveChoice(BaseModel):
    id: str | None = None     # None = follow the newest plan automatically


@router.put("/plan/active")
def set_active(body: ActiveChoice, request: Request) -> dict:
    try:
        st = _plans(request).set_active(body.id)
    except KeyError as e:
        raise HTTPException(404, "plan not found") from e
    return {"mode": st["mode"], "id": st.get("id")}


@router.post("/plans/upload")
async def upload(request: Request, name: str, activate: bool = True) -> dict:
    """Raw file in the body (no multipart, simpler for old WebViews): POST /api/plans/upload?name=x.pln"""
    data = await request.body()
    if len(data) > MAX_PLAN_BYTES:
        raise HTTPException(413, "file too large")
    try:
        key, plan = _local(request).add_upload(name, data)
    except PlanError as e:
        raise HTTPException(422, str(e)) from e
    pid = f"local:{key}"
    if activate:
        _plans(request).set_active(pid)
    return {"id": pid, "title": plan["title"]}


class ManualPlan(BaseModel):
    dep: str
    arr: str
    route: str = ""
    cruise: int = 0
    type: str = "VFR"
    alternates: list[str] = []
    activate: bool = True


@router.post("/plans/manual")
def manual(body: ManualPlan, request: Request) -> dict:
    plans = _plans(request)
    try:
        plan = plans.build_manual(body.dep, body.arr, body.route, body.cruise, body.type, body.alternates)
        key = _local(request).add_manual(plan)
    except PlanError as e:
        raise HTTPException(422, str(e)) from e
    pid = f"local:{key}"
    if body.activate:
        plans.set_active(pid)
    return {"id": pid, "title": plan["title"]}


@router.delete("/plans/{plan_id:path}", dependencies=[Depends(require_pin)])
def delete(plan_id: str, request: Request) -> dict:
    pid, _, key = plan_id.partition(":")
    if pid != "local":
        raise HTTPException(409, "only plans uploaded or written in Kneedeck can be deleted here")
    if not _local(request).delete(key):
        raise HTTPException(404, "plan not found")
    return {"deleted": plan_id}
