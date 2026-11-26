"""Plans saved in folders by Little Navmap (.lnmpln) or MSFS / other planners (.pln)."""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path

from ...core.plan import PlanError, parse_plan
from ...schema import Field
from ..base import OK, WARNING, Health, register
from . import PlanProvider, summary

log = logging.getLogger(__name__)
EXT = (".lnmpln", ".pln")
MAX_FILES = 2000


def default_folders(settings=None) -> list[Path]:
    """LNM's default folder on this PC, and the plans the agent sent to <data>/sync/plans."""
    home = Path.home()
    cands = [home / "Documents" / "Little Navmap Files", home / "OneDrive" / "Documents" / "Little Navmap Files"]
    if settings is not None:
        cands.append(settings.data_dir / "sync" / "plans")
    return [p for p in cands if p.is_dir()]


@register
class PlanFolders(PlanProvider):
    id = "folders"
    name = "prov.folders.name"
    description = "prov.folders.desc"
    capabilities = frozenset({"lnmpln", "pln"})
    fields = (
        Field("folders", "text", "prov.folders.folders", "", help="prov.folders.folders.help"),
        Field("recursive", "bool", "prov.folders.recursive", True),
    )

    @classmethod
    def default_on(cls, settings) -> bool:
        return bool(default_folders(settings))

    def __init__(self, options, settings):
        super().__init__(options, settings)
        self._cache: dict[str, tuple[float, dict | None]] = {}   # path -> (mtime, plan or None if unreadable)
        self._lock = threading.Lock()

    @property
    def folders(self) -> list[Path]:
        text = self.options["folders"].strip()
        if not text:
            return default_folders(self.settings)
        return [Path(p.strip()) for p in text.replace("\n", ";").split(";") if p.strip()]

    def health(self) -> Health:
        fs = self.folders
        if not fs:
            return Health(WARNING, "prov.folders.h.none")
        missing = [str(f) for f in fs if not f.is_dir()]
        if missing:
            return Health(WARNING, "prov.folders.h.missing", {"path": ", ".join(missing)})
        return Health(OK, "prov.folders.h.ok", {"n": len(self.list()), "folders": len(fs)})

    def _files(self):
        for i, root in enumerate(self.folders):
            if not root.is_dir():
                continue
            walker = os.walk(root) if self.options["recursive"] else [(str(root), [], os.listdir(root))]
            for d, _, files in walker:
                for f in files:
                    if f.lower().endswith(EXT):
                        p = Path(d) / f
                        yield f"{i}/{p.relative_to(root).as_posix()}", p

    def _read(self, path: Path) -> dict | None:
        try:
            mtime = path.stat().st_mtime
        except OSError:
            return None
        key = str(path)
        with self._lock:
            hit = self._cache.get(key)
            if hit and hit[0] == mtime:
                return hit[1]
        try:
            plan = parse_plan(path.name, path.read_bytes())
        except (OSError, PlanError) as e:
            log.info("skipping plan %s: %s", path, e)
            plan = None
        with self._lock:
            self._cache[key] = (mtime, plan)
        return plan

    def list(self) -> list[dict]:
        found = []
        for n, (key, p) in enumerate(self._files()):
            if n >= MAX_FILES:
                break
            try:
                found.append((p.stat().st_mtime, key, p))
            except OSError:
                continue
        # LNM saves each plan twice (.lnmpln + exported .pln): list the .pln only when it is alone
        lnm_twins = {p.with_suffix("").as_posix().lower() for _, _, p in found if p.suffix.lower() == ".lnmpln"}
        found = [f for f in found if not (f[2].suffix.lower() == ".pln" and f[2].with_suffix("").as_posix().lower() in lnm_twins)]
        out = []
        for mtime, key, p in sorted(found, reverse=True):
            plan = self._read(p)
            if plan is not None:
                out.append(summary(key, p.name, mtime, plan))
        return out

    def get(self, key: str) -> dict | None:
        idx, _, rel = key.partition("/")
        try:
            root = self.folders[int(idx)].resolve()
        except (ValueError, IndexError):
            return None
        p = (root / rel).resolve()
        if root not in p.parents or not p.is_file() or not p.name.lower().endswith(EXT):
            return None
        return self._read(p)
