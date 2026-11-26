"""Charts, weather and map tiles API."""

from __future__ import annotations

from urllib.error import URLError

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel

router = APIRouter()


@router.get("/api/charts/{icao}")
def charts(icao: str, request: Request) -> list[dict]:
    return request.app.state.charts.list(icao)


@router.get("/api/layout/{icao}")
def layout(icao: str, request: Request) -> dict:
    """Airport layout (runways, taxiways, aprons, stands...) for the map under the live aircraft (P4c)."""
    lay = request.app.state.charts.layout(icao)
    if lay is None:
        raise HTTPException(404, "no airport layout for this airport (amdbgen data not found)")
    return lay


@router.get("/charts/file/{chart_id:path}")
def chart_file(chart_id: str, request: Request) -> FileResponse:
    p = request.app.state.charts.file(chart_id)
    if p is None:
        raise HTTPException(404, "chart not found")
    return FileResponse(p, media_type="application/pdf", filename=p.name, content_disposition_type="inline")


@router.get("/api/wx")
def wx(request: Request, ids: str = "") -> dict:
    """Saved copy only: never goes online."""
    return request.app.state.weather.get(ids.split(","))


class WxRefresh(BaseModel):
    ids: list[str]


@router.put("/api/wx")
def wx_refresh(body: WxRefresh, request: Request) -> dict:
    """The Refresh button: the only moment the server fetches weather."""
    try:
        return request.app.state.weather.refresh(body.ids)
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from e
    except (URLError, OSError, ValueError) as e:
        raise HTTPException(502, f"weather not available: {e}") from e


@router.get("/api/map/styles")
def map_styles(request: Request) -> list[dict]:
    return request.app.state.tiles.styles()


@router.get("/tiles/{style}/{z}/{x}/{y}.png")
def tile(style: str, z: int, x: int, y: int, request: Request) -> Response:
    try:
        data = request.app.state.tiles.tile(style, z, x, y)
    except (URLError, OSError) as e:
        raise HTTPException(502, f"tile not available: {e}") from e
    if data is None:
        raise HTTPException(404, "unknown style or tile")
    return Response(data, media_type="image/png", headers={"Cache-Control": "max-age=604800"})
