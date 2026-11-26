"""Optional modules (feature switches, DESIGN.md §3.3).

A module is described by `ModuleInfo`. When a module is off, the client hides it and its API routes
answer 404 (routers check `modules.enabled(id)`). Modules not yet implemented carry the phase that
will bring them and cannot be switched on.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..schema import Field, coerce, defaults

if TYPE_CHECKING:
    from ..config import Settings


@dataclass(frozen=True)
class ModuleInfo:
    id: str
    name: str            # i18n key
    description: str     # i18n key
    default_enabled: bool
    core: bool = False   # always on, shown for information only
    phase: str = ""      # e.g. "P4" while not implemented
    fields: tuple = ()   # module settings (schema.Field), shown under its switch on /config


TOUR_FIELDS = (
    Field("export_dir", "path", "cfg.tour.export_dir", "", help="cfg.tour.export_dir.help"),
    Field("progress", "select", "cfg.tour.progress", "lnm", help="cfg.tour.progress.help",
          options=(("lnm", "cfg.tour.progress.lnm"), ("kneedeck", "cfg.tour.progress.kneedeck"),
                   ("both", "cfg.tour.progress.both"))),
)


MODULES = [
    ModuleInfo("plan", "mod.plan", "mod.plan.desc", True, core=True),
    ModuleInfo("airports", "mod.airports", "mod.airports.desc", True, core=True),
    ModuleInfo("charts", "mod.charts", "mod.charts.desc", True, core=True),
    ModuleInfo("tools", "mod.tools", "mod.tools.desc", True, core=True),
    ModuleInfo("weather", "mod.weather", "mod.weather.desc", True, core=True),
    ModuleInfo("checklists", "mod.checklists", "mod.checklists.desc", True),
    ModuleInfo("kneeboard", "mod.kneeboard", "mod.kneeboard.desc", True),
    ModuleInfo("map", "mod.map", "mod.map.desc", True),
    ModuleInfo("live", "mod.live", "mod.live.desc", False),
    ModuleInfo("logbook", "mod.logbook", "mod.logbook.desc", False),
    ModuleInfo("tour", "mod.tour", "mod.tour.desc", False, fields=TOUR_FIELDS),
]
BY_ID = {m.id: m for m in MODULES}


class ModuleManager:
    def __init__(self, settings: Settings):
        self.settings = settings

    def enabled(self, mid: str) -> bool:
        m = BY_ID.get(mid)
        if m is None or m.phase:
            return False
        if m.core:
            return True
        cfg = (self.settings.config.get("modules") or {}).get(mid) or {}
        return bool(cfg.get("enabled", m.default_enabled))

    def set_enabled(self, mid: str, on: bool) -> None:
        m = BY_ID.get(mid)
        if m is None:
            raise KeyError(mid)
        if m.core or m.phase:
            raise PermissionError(f"module {mid} cannot be switched")
        self.settings.config.setdefault("modules", {}).setdefault(mid, {})["enabled"] = bool(on)
        self.settings.save()

    def options(self, mid: str) -> dict:
        m = BY_ID[mid]
        out = defaults(list(m.fields))
        cfg = (self.settings.config.get("modules") or {}).get(mid) or {}
        out.update({k: v for k, v in (cfg.get("options") or {}).items() if k in out})
        return out

    def set_options(self, mid: str, values: dict) -> dict:
        """Validate (schema.ValidationError) and save the settings of one module."""
        m = BY_ID[mid]
        opts = self.options(mid)
        opts.update(coerce(list(m.fields), values, partial=True))
        self.settings.config.setdefault("modules", {}).setdefault(mid, {})["options"] = opts
        self.settings.save()
        return opts

    def describe(self) -> list[dict]:
        return [{"id": m.id, "name": m.name, "description": m.description, "core": m.core,
                 "phase": m.phase, "enabled": self.enabled(m.id),
                 "fields": [f.to_json() for f in m.fields], "options": self.options(m.id)} for m in MODULES]
