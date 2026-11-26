"""Magnetic variation from the World Magnetic Model (NOAA, public domain) via pygeomag (MIT).

Used when a data source has no (or only outdated) variation, e.g. OurAirports. WMM2025 is valid 2025-2030.
"""

from __future__ import annotations

import datetime as _dt
import threading
from functools import lru_cache

_LOCK = threading.Lock()


@lru_cache(maxsize=1)
def _model():
    from pygeomag import GeoMag

    return GeoMag(coefficients_file="wmm/WMM_2025.COF")


def _decimal_year(d: _dt.date | None = None) -> float:
    d = d or _dt.date.today()
    start = _dt.date(d.year, 1, 1)
    days = (_dt.date(d.year + 1, 1, 1) - start).days
    return d.year + (d - start).days / days


def wmm_magvar(lat: float, lon: float, when: _dt.date | None = None) -> float:
    """Declination in degrees, east positive, rounded to 0.1."""
    with _LOCK:   # the model object caches state between calls
        return round(_model().calculate(glat=lat, glon=lon, alt=0, time=_decimal_year(when)).d, 1)
