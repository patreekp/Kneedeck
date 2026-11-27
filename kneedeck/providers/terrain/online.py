"""Open-Meteo elevation API (Copernicus DEM, about 90 m; free, no account): terrain when no local tiles are there.

The Terrain service caches the profile of each plan, so the server goes online once per route.
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request

from ... import __version__
from ...schema import Field
from ..base import OK, Health, register
from . import TerrainProvider

API = "https://api.open-meteo.com/v1/elevation"
BATCH = 100          # coordinates per request (the API's limit)
M_TO_FT = 3.28084


@register
class OpenMeteoElevation(TerrainProvider):
    id = "openmeteo"
    name = "Open-Meteo elevation"
    description = "prov.ome.desc"
    capabilities = frozenset({"online"})
    default_enabled = True
    fields = (Field("url", "url", "prov.ome.url", API, help="prov.ome.url.help"),)

    def health(self) -> Health:
        return Health(OK, "prov.ome.h.ok")

    def _get(self, pts: list[tuple[float, float]]) -> list:
        q = urllib.parse.urlencode({"latitude": ",".join(f"{a:.5f}" for a, _ in pts),
                                    "longitude": ",".join(f"{b:.5f}" for _, b in pts)}, safe=",")
        req = urllib.request.Request(f"{self.options['url']}?{q}", headers={"User-Agent": f"kneedeck/{__version__}"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read()).get("elevation") or []

    def elevations(self, points):
        out: list[float | None] = []
        for i in range(0, len(points), BATCH):
            chunk = points[i:i + BATCH]
            got = self._get(chunk)
            out += [round(v * M_TO_FT) if isinstance(v, (int, float)) else None for v in got]
            out += [None] * (len(chunk) - len(got))
        return out
