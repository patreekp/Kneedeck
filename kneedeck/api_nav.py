"""Navdata API for the flying client: airports, search, radial/DME, map objects."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

router = APIRouter(prefix="/api")


def _nav(request: Request):
    return request.app.state.navdata


@router.get("/apt/{icao}")
def airport(icao: str, request: Request) -> dict:
    a = _nav(request).airport(icao)
    charts = request.app.state.charts.list(icao.upper())
    if a is None:
        if charts:    # an airport the data sources don't know, but the user has charts for
            return {"icao": icao.upper(), "missing": True, "charts": charts}
        raise HTTPException(404, {"icao": icao.upper(), "missing": True})
    return dict(a, charts=charts)


@router.get("/search")
def search(request: Request, q: str = "", limit: int = Query(40, ge=1, le=200)) -> dict:
    return _nav(request).search(q, limit)


@router.get("/locate")
def locate(request: Request, q: str) -> dict:
    p = _nav(request).locate(q)
    if p is None:
        raise HTTPException(404, "not_found")
    return p


@router.get("/radial")
def radial(request: Request, q: str = "", lat: float | None = None, lon: float | None = None,
           vor: str = "", dest: str = "") -> dict:
    return _nav(request).radial(q, lat, lon, vor, dest)


@router.get("/map")
def map_objects(request: Request, bbox: str, z: int = 8, layers: str = "") -> dict:
    try:
        s, w, n, e = (float(x) for x in bbox.split(","))
    except ValueError as ex:
        raise HTTPException(422, "bbox must be south,west,north,east") from ex
    return _nav(request).map_features(s, w, n, e, z, {x for x in layers.split(",") if x})
