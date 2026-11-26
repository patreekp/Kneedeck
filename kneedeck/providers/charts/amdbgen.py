"""amdbgen (AMDB Bridge) charts (P5a): aerodrome and approach charts made from the simulator's own data.

amdbgen needs MSFS, so it runs where MSFS is installed: the Kneedeck agent on the simulator PC ("agent" mode,
the agent asks the server for work), or this server itself when Kneedeck runs on that PC ("local" mode).
Results land in <data>/amdbgen/{carte,build}/<ICAO>; charts made earlier elsewhere (e.g. by the old
`genera_carte.py`) are read from the extra folders. The airport layout on the map comes from build/<ICAO>.
"""

from __future__ import annotations

from pathlib import Path

from ...schema import Field
from ..base import OK, WARNING, Health, register
from .folders import ChartFolders

MODES = (("agent", "prov.amdbgen.mode.agent"), ("local", "prov.amdbgen.mode.local"))


@register
class Amdbgen(ChartFolders):
    id = "amdbgen"
    name = "prov.amdbgen.name"
    description = "prov.amdbgen.desc"
    capabilities = frozenset({"pdf", "fetch"})
    default_enabled = True
    fields = (
        Field("mode", "select", "prov.amdbgen.mode", "agent", options=MODES),
        Field("auto", "bool", "prov.amdbgen.auto", True, help="prov.amdbgen.auto.help"),
        Field("folders", "text", "prov.amdbgen.folders", "", help="prov.amdbgen.folders.help"),
        Field("exe", "text", "prov.amdbgen.exe", "", help="prov.amdbgen.exe.help"),
        Field("work", "text", "prov.amdbgen.work", "", help="prov.amdbgen.work.help"),
    )

    @property
    def root(self) -> Path:
        return self.settings.data_dir / "amdbgen"

    @property
    def folders(self) -> list[Path]:
        extra = [Path(p.strip()) for p in self.options["folders"].replace("\n", ";").split(";") if p.strip()]
        return [self.root / "carte", *extra]

    def health(self) -> Health:
        missing = [str(f) for f in self.folders[1:] if not f.is_dir()]
        if missing:
            return Health(WARNING, "prov.charts.h.missing", {"path": ", ".join(missing)})
        n = len({d.name for f in self.folders if f.is_dir() for d in f.iterdir() if d.is_dir() and len(d.name) in (3, 4)})
        return Health(OK, "prov.amdbgen.h.ok", {"n": n, "mode": self.options["mode"]})

    def have(self, icao: str) -> set[str]:
        """PDF names already here for this airport: the generator skips them."""
        return {p.name for f in self.folders for p in (f / icao.upper()).glob("*.pdf")}

    def fetch(self, icao: str, jobs, auto: bool = False) -> bool:
        """Queue the airport (the agent or the local worker picks it up). False: this provider doesn't take it."""
        if auto and not self.options["auto"]:
            return False
        return jobs.enqueue(icao, self.id, force=not auto)
