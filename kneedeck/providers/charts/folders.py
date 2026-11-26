"""PDF charts in folders: <folder>/<ICAO>/*.pdf, or <folder>/<ICAO>*.pdf.

Kneedeck's own <data>/charts (where amdbgen and ChartFox will write) is always included.
"""

from __future__ import annotations

from pathlib import Path

from ...schema import Field
from ..base import OK, WARNING, Health, register
from . import ChartProvider, classify, sort_key


@register
class ChartFolders(ChartProvider):
    id = "folders"
    name = "prov.charts.name"
    description = "prov.charts.desc"
    capabilities = frozenset({"pdf"})
    default_enabled = True
    fields = (Field("folders", "text", "prov.charts.folders", "", help="prov.charts.folders.help"),)

    @property
    def folders(self) -> list[Path]:
        own = self.settings.data_dir / "charts"
        extra = [Path(p.strip()) for p in self.options["folders"].replace("\n", ";").split(";") if p.strip()]
        return [own, *extra]

    def health(self) -> Health:
        missing = [str(f) for f in self.folders[1:] if not f.is_dir()]
        if missing:
            return Health(WARNING, "prov.charts.h.missing", {"path": ", ".join(missing)})
        n = sum(1 for f in self.folders if f.is_dir() for d in f.iterdir() if d.is_dir() and len(d.name) in (3, 4))
        return Health(OK, "prov.charts.h.ok", {"n": n})

    def list(self, icao: str) -> list[dict]:
        icao = icao.upper()
        out, seen = [], set()
        for i, root in enumerate(self.folders):
            if not root.is_dir():
                continue
            cands = []
            sub = root / icao
            if sub.is_dir():
                cands += [(p, f"{i}/{icao}/{p.name}") for p in sub.iterdir()]
            cands += [(p, f"{i}/{p.name}") for p in root.glob(f"{icao}*.pdf")]
            for p, ref in sorted(cands):
                if p.suffix.lower() != ".pdf" or not p.is_file():
                    continue
                c = dict(classify(p.stem, icao), ref=ref)
                key = (c["kind"], c["label"].lower())
                if key in seen:       # same chart in two folders: the first folder wins
                    continue
                seen.add(key)
                out.append(c)
        return sorted(out, key=sort_key)

    def file(self, ref: str) -> Path | None:
        idx, _, rel = ref.partition("/")
        try:
            root = self.folders[int(idx)].resolve()
        except (ValueError, IndexError):
            return None
        p = (root / rel).resolve()
        if root not in p.parents or p.suffix.lower() != ".pdf" or not p.is_file():
            return None
        return p
