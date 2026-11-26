"""Plans from every active provider, the active plan, and the "full" plan the client shows.

Active plan (state/active_plan.json):
    {"mode": "auto"}                      follow the newest plan of any source (default)
    {"mode": "fixed", "id": ..., "plan": {...}}   chosen by the user; the copy survives if the file goes away
Plan ids are "<provider id>:<key>".
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING

from ...core.plan import PlanError, plan_legs

log = logging.getLogger(__name__)

if TYPE_CHECKING:
    from ...config import Settings
    from ..manager import ProviderManager
    from ..navdata.service import Navdata


class Plans:
    def __init__(self, settings: Settings, providers: ProviderManager, navdata: Navdata):
        self.settings, self.pm, self.nav = settings, providers, navdata
        self._lock = threading.Lock()

    # ---- listing ---------------------------------------------------------------------------------
    def list(self) -> list[dict]:
        out = []
        for p in self.pm.active("plans"):
            try:
                items = p.list()
            except Exception:
                log.exception("plans %s: list failed", p.id)
                continue
            out += [dict(s, id=f"{p.id}:{s['key']}", source=p.id) for s in items]
        return sorted(out, key=lambda s: s["mtime"], reverse=True)

    def get(self, plan_id: str) -> dict | None:
        pid, _, key = (plan_id or "").partition(":")
        prov = next((p for p in self.pm.active("plans") if p.id == pid), None)
        return prov.get(key) if prov and key else None

    def provider(self, pid: str):
        return next((p for p in self.pm.active("plans") if p.id == pid), None)

    # ---- active plan -----------------------------------------------------------------------------
    @property
    def _state_path(self) -> Path:
        return self.settings.data_dir / "state" / "active_plan.json"

    def _state(self) -> dict:
        try:
            return json.loads(self._state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"mode": "auto"}

    def _save_state(self, st: dict) -> None:
        self._state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self._state_path)

    def set_active(self, plan_id: str | None) -> dict:
        """plan_id None = automatic mode."""
        with self._lock:
            if plan_id is None:
                st = {"mode": "auto"}
            else:
                plan = self.get(plan_id)
                if plan is None:
                    raise KeyError(plan_id)
                st = {"mode": "fixed", "id": plan_id, "plan": plan, "set_at": int(time.time())}
            self._save_state(st)
        return st

    def active(self) -> tuple[str, str | None, dict | None]:
        """(mode, id, plan)."""
        st = self._state()
        if st.get("mode") == "fixed" and st.get("id"):
            fresh = self.get(st["id"])                      # follow edits of the same file
            return "fixed", st["id"], fresh or st.get("plan")
        for s in self.list():
            plan = self.get(s["id"])
            if plan:
                return "auto", s["id"], plan
        return "auto", None, None

    # ---- full plan for the client ----------------------------------------------------------------
    def full(self) -> dict:
        mode, pid, plan = self.active()
        if plan is None:
            return {"mode": mode, "id": None, "plan": None}
        apts = {"dep": self.nav.airport(plan["dep"]), "arr": self.nav.airport(plan["arr"])}
        for i, alt in enumerate(plan.get("alternates") or [], 1):
            apts[f"alt{i}"] = self.nav.airport(alt)
        cache: dict[tuple[float, float], float] = {}

        def magvar_at(lat: float, lon: float) -> float:
            k = (round(lat, 1), round(lon, 1))
            if k not in cache:
                cache[k] = self.nav.magvar(lat, lon)
            return cache[k]

        legs, total = plan_legs(plan, magvar_at)
        atc = self.nav.route_atc([(w["lat"], w["lon"]) for w in plan["wpts"]], plan.get("cruise") or None)
        return {"mode": mode, "id": pid, "key": flight_key(pid, plan),
                "plan": dict(plan, wpts=legs, nm=total), "apts": apts, "atc": atc}

    # ---- manual plans ----------------------------------------------------------------------------
    def build_manual(self, dep: str, arr: str, route: str = "", cruise: int = 0, ftype: str = "VFR",
                     alternates: list[str] | None = None) -> dict:
        """Resolve idents with the navdata sources; raises PlanError listing the unknown ones."""
        idents = [dep.strip().upper()] + [x for x in route.upper().replace(",", " ").split() if x] + [arr.strip().upper()]
        wpts, missing, near = [], [], None
        for i, ident in enumerate(idents):
            if i in (0, len(idents) - 1):
                a = self.nav.airport(ident)
                loc = {"lat": a["lat"], "lon": a["lon"], "desc": a.get("name", "")} if a and a.get("lat") is not None else None
                kind = "AIRPORT"
            else:
                loc = self.nav.locate(ident, near)
                kind = "WAYPOINT"
            if loc is None:
                missing.append(ident)
                continue
            near = (loc["lat"], loc["lon"])
            wpts.append({"id": ident, "name": a.get("name", "") if kind == "AIRPORT" and a else "", "type": kind,
                         "comment": "", "lat": loc["lat"], "lon": loc["lon"], "alt": int(cruise or 0)})
        if missing:
            raise PlanError("unknown: " + " ".join(missing))
        return {"format": "manual", "title": f"{idents[0]} → {idents[-1]}", "type": (ftype or "").upper(),
                "cruise": int(cruise or 0), "aircraft": "", "dep": idents[0], "arr": idents[-1],
                "alternates": [x.strip().upper() for x in alternates or [] if x.strip()], "wpts": wpts}


def flight_key(plan_id: str | None, plan: dict) -> str:
    """Stable, file-safe key of a flight, for its kneeboard and whiteboard: "LIRA-DTTA-3f9a1c"."""
    h = hashlib.sha1((plan_id or plan["title"]).encode("utf-8")).hexdigest()[:6]
    return f"{plan['dep']}-{plan['arr']}-{h}".replace("/", "_")


__all__ = ["PlanError", "Plans", "flight_key"]
