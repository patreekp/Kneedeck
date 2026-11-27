"""Terrain providers: ground elevation for points, for the vertical profile (DESIGN.md §10).

A provider answers `elevations(points)` with one value per (lat, lon) point, in feet above mean sea level,
None where it has no data. The Terrain service asks the providers in priority order and lets the next one
fill the points the previous one could not answer.
"""

from __future__ import annotations

from ..base import Provider


class TerrainProvider(Provider):
    kind = "terrain"

    def elevations(self, points: list[tuple[float, float]]) -> list[float | None]:
        return [None] * len(points)
