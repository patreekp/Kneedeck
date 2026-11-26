"""OpenStreetMap and CARTO basemaps."""

from __future__ import annotations

import urllib.parse
import urllib.request

from ... import __version__
from ...schema import Field
from ..base import OK, WARNING, Health, register
from . import TileProvider, darken_png


def _download(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": f"kneedeck/{__version__} (flight-sim EFB, tile cache)"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read()


@register
class OpenStreetMap(TileProvider):
    id = "osm"
    name = "OpenStreetMap"
    description = "prov.osm.desc"
    default_enabled = True
    fields = (Field("url", "url", "prov.osm.url", "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
                    help="prov.osm.url.help"),)
    ATTR = "© OpenStreetMap contributors"

    def health(self) -> Health:
        return Health(OK, "prov.osm.h.ok")

    def styles(self):
        return [{"id": "osm", "name": "OpenStreetMap", "dark": False, "attribution": self.ATTR},
                {"id": "osm-dark", "name": "OpenStreetMap (dark)", "dark": True, "attribution": self.ATTR}]

    def fetch(self, style, z, x, y):
        if style == "osm":
            return _download(self.options["url"].format(z=z, x=x, y=y))
        if style == "osm-dark":
            return darken_png(self.fetch("osm", z, x, y))
        return None


@register
class Carto(TileProvider):
    id = "carto"
    name = "CARTO"
    description = "prov.carto.desc"
    fields = (Field("api_key", "secret", "prov.carto.key", help="prov.carto.key.help"),)
    URL = "https://basemaps.cartocdn.com/rastertiles/{style}/{z}/{x}/{y}.png"
    ATTR = "© OpenStreetMap contributors © CARTO"

    @classmethod
    def default_on(cls, settings) -> bool:
        from ..base import secret_env_name
        return bool(settings.secret(secret_env_name(cls, "api_key")))

    def health(self) -> Health:
        if not self.secret("api_key"):
            return Health(WARNING, "prov.carto.h.nokey")
        return Health(OK, "prov.carto.h.ok")

    def styles(self):
        if not self.secret("api_key"):
            return []
        return [{"id": "carto-light", "name": "CARTO light", "dark": False, "attribution": self.ATTR},
                {"id": "carto-dark", "name": "CARTO dark", "dark": True, "attribution": self.ATTR}]

    def fetch(self, style, z, x, y):
        key = self.secret("api_key")
        if style not in ("carto-light", "carto-dark") or not key:
            return None
        name = "light_all" if style == "carto-light" else "dark_all"
        return _download(self.URL.format(style=name, z=z, x=x, y=y) + "?key=" + urllib.parse.quote(key))
