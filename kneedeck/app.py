"""HTTP application."""

from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .api_charts import router as charts_router
from .api_config import router as config_router
from .api_aircraft import router as aircraft_router
from .api_pack import router as pack_router
from .api_content import router as content_router
from .api_flights import router as flights_router
from .api_live import router as live_router
from .api_logbook import router as logbook_router
from .api_media import router as media_router
from .api_nav import router as nav_router
from .api_plans import router as plans_router
from .api_sync import router as sync_router
from .api_tour import router as tour_router
from .config import Settings
from .inbox import Inbox
from .modules.tour.autoexport import AutoExport
from .modules.tour.tours import Tours
from .modules.base import ModuleManager
from .modules.live.hub import LiveHub
from .modules.live.replay import Replay
from .modules.logbook.recorder import Recorder
from .providers import builtin  # noqa: F401 - registers the built-in providers
from .providers.manager import ProviderManager
from .providers.navdata.service import Navdata
from .providers.plans.service import Plans
from .providers.services import Charts, Terrain, Tiles, Weather

WEB_DIR = Path(__file__).resolve().parent / "web"


def _nearest_airport(app: FastAPI, lat: float, lon: float, radius_nm: float = 5) -> dict | None:
    from .core.geo import bbox_around, gc_nm
    s, w, n, e = bbox_around(lat, lon, radius_nm)
    try:
        apts = app.state.navdata.map_features(s, w, n, e, 14, {"apt"}).get("apt") or []
    except Exception:
        return None
    best = min(apts, key=lambda a: gc_nm((lat, lon), (a["lat"], a["lon"])), default=None)
    if best is None or gc_nm((lat, lon), (best["lat"], best["lon"])) > radius_nm:
        return None
    return {"icao": best["id"], "name": best.get("name") or "", "lat": best["lat"], "lon": best["lon"]}


def _tour_ctx(app: FastAPI) -> tuple:
    """What the tour auto export needs, read fresh at every check."""
    st = app.state
    lnm = next((p for p in st.providers.active("navdata") if p.id == "lnm"), None)
    aliases = getattr(lnm, "aliases", {}) if lnm else {}
    return (st.tours, st.modules.enabled("tour"), st.modules.options("tour"), lambda t: t.legs(aliases),
            lambda code: st.navdata.pm.first("navdata", "airport", code), st.settings.language)


def create_app(settings: Settings) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.tour_export.start()
        stop = threading.Event()

        def ticker():          # close a recorded flight whose data stopped (sim closed)
            while not stop.wait(60):
                try:
                    if app.state.modules.enabled("logbook") and app.state.recorder.tick():
                        app.state.tour_export.kick()
                except Exception:
                    logging.getLogger("kneedeck.logbook").exception("logbook tick")

        threading.Thread(target=ticker, name="kneedeck-logbook", daemon=True).start()
        yield
        stop.set()
        app.state.tour_export.stop()
        app.state.replay.stop()

    app = FastAPI(title="Kneedeck", version=__version__, docs_url="/api/docs", redoc_url=None, lifespan=lifespan)
    app.state.settings = settings
    app.state.providers = ProviderManager(settings)
    app.state.modules = ModuleManager(settings)
    app.state.inbox = Inbox(settings.data_dir)
    # the name of the single tour of earlier versions (a module setting then), for moving it into tours/
    legacy = (((settings.config.get("modules") or {}).get("tour") or {}).get("options") or {}).get("name")
    app.state.tours = Tours(settings.data_dir, legacy_name=lambda: legacy or "Tour")
    app.state.navdata = Navdata(app.state.providers)
    app.state.plans = Plans(settings, app.state.providers, app.state.navdata)
    app.state.charts = Charts(app.state.providers)
    app.state.weather = Weather(settings, app.state.providers, app.state.navdata)
    app.state.tiles = Tiles(settings, app.state.providers)
    app.state.terrain = Terrain(settings, app.state.providers)
    app.state.tour_export = AutoExport(lambda: _tour_ctx(app))
    app.state.live = LiveHub()
    app.state.replay = Replay(app.state.live)
    app.state.recorder = Recorder(settings.data_dir, lambda lat, lon: _nearest_airport(app, lat, lon))
    app.state.tours.own = app.state.recorder
    app.state.recorder.active_plan = lambda: app.state.plans.active()[1]
    app.state.tours.source = lambda: (app.state.modules.options("tour").get("progress") or "lnm") \
        if app.state.modules.enabled("logbook") else "lnm"

    def record(st: dict) -> None:
        if app.state.modules.enabled("logbook") and app.state.recorder.feed(st):
            app.state.tour_export.kick()

    app.state.live.listeners.append(record)

    @app.get("/api/health")
    def health() -> dict:
        return {"name": "kneedeck", "version": __version__}

    @app.get("/api/client")
    def client(request: Request) -> dict:
        """What the flying client needs at start: language, units, theme, enabled modules."""
        st = request.app.state
        return {
            "version": __version__,
            "general": st.settings.general,
            "modules": [m["id"] for m in st.modules.describe() if m["enabled"]],
        }

    app.include_router(config_router)
    app.include_router(nav_router)
    app.include_router(plans_router)
    app.include_router(charts_router)
    app.include_router(media_router)
    app.include_router(content_router)
    app.include_router(aircraft_router)
    app.include_router(pack_router)
    app.include_router(flights_router)
    app.include_router(sync_router)
    app.include_router(tour_router)
    app.include_router(live_router)
    app.include_router(logbook_router)

    @app.get("/config", include_in_schema=False)
    def config_page() -> FileResponse:
        return FileResponse(WEB_DIR / "config.html")

    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")

    @app.middleware("http")
    async def revalidate_client(request, call_next):
        """The tablet's page and scripts: always ask the server (a cheap 304 when unchanged). Without this the
        Android WebView may keep an old map.js for days after an update."""
        resp = await call_next(request)
        if request.method == "GET" and not request.url.path.startswith(("/api/", "/tiles/", "/charts/", "/vendor/")):
            resp.headers.setdefault("Cache-Control", "no-cache")
        return resp
    return app
