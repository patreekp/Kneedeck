"""aviationweather.gov (NOAA, public, no account): real-world METAR and TAF.

The server goes online only when the user presses Refresh (DESIGN.md: offline-friendly); the result is
kept in <data>/state/wx.json.
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request

from ... import __version__
from ...schema import Field
from ..base import OK, Health, register
from . import WeatherProvider

API = "https://aviationweather.gov/api/data/metar"


@register
class AviationWeather(WeatherProvider):
    id = "aviationweather"
    name = "aviationweather.gov"
    description = "prov.awc.desc"
    capabilities = frozenset({"metar", "taf"})
    default_enabled = True
    fields = (Field("url", "url", "prov.awc.url", API, help="prov.awc.url.help"),)

    def health(self) -> Health:
        return Health(OK, "prov.awc.h.ok")

    def _get(self, params: dict) -> list[dict]:
        q = urllib.parse.urlencode(dict(params, format="json", taf="true"), safe=",")
        req = urllib.request.Request(f"{self.options['url']}?{q}", headers={"User-Agent": f"kneedeck/{__version__}"})
        with urllib.request.urlopen(req, timeout=20) as r:
            body = r.read()
        return json.loads(body) if body.strip() else []

    def metars(self, ids):
        if not ids:
            return {}
        return {d["icaoId"]: d for d in self._get({"ids": ",".join(ids)}) if d.get("icaoId")}

    def near(self, lat, lon, radius_nm):
        d = radius_nm / 60.0 * 1.2
        return self._get({"bbox": f"{lat - d:.2f},{lon - d:.2f},{lat + d:.2f},{lon + d:.2f}"})
