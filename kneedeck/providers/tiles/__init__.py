"""Map background providers. Tiles always go through the server and are cached in <data>/cache/tiles:
works offline once seen, keys stay on the server, old tablets do less work.
"""

from __future__ import annotations

import io

from ..base import Provider


class TileProvider(Provider):
    kind = "tiles"

    def styles(self) -> list[dict]:
        """[{id, name, dark, attribution}]  ids are global, e.g. "osm", "carto-dark"."""
        return []

    def fetch(self, style: str, z: int, x: int, y: int) -> bytes | None:
        """PNG bytes of one tile, None if this provider doesn't serve the style."""
        return None


def darken_png(data: bytes) -> bytes:
    """Light map -> dark: invert, put hues back, soften. Done once on the server, not by the tablet's GPU."""
    from PIL import Image, ImageOps

    im = ImageOps.invert(Image.open(io.BytesIO(data)).convert("RGB")).convert("HSV")
    h, s, v = im.split()
    im = Image.merge("HSV", (h.point(lambda c: (c + 128) % 256), s.point(lambda c: int(c * 0.55)),
                             v.point(lambda c: int(c * 0.8)))).convert("RGB")
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return buf.getvalue()
