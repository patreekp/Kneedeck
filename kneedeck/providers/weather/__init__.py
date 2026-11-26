"""Weather providers. A provider returns observations in the aviationweather.gov JSON shape, which the
client reads: icaoId, lat, lon, obsTime, rawOb, rawTaf, wdir, wspd, wgst, visib, altim, temp, dewp,
clouds [{cover, base}], fltCat. Other sources must map to these keys.
"""

from __future__ import annotations

from ..base import Provider


class WeatherProvider(Provider):
    kind = "weather"

    def metars(self, ids: list[str]) -> dict[str, dict]:
        """{ICAO: observation} for the stations that report."""
        return {}

    def near(self, lat: float, lon: float, radius_nm: float) -> list[dict]:
        """Observations of the stations around a point (for airports without their own METAR)."""
        return []
