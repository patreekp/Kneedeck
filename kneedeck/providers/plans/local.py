"""Plans kept by Kneedeck itself in <data>/plans: uploaded from a tablet, or written by hand."""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from ...core.plan import PlanError, parse_plan
from ..base import OK, Health, register
from . import PlanProvider, summary

_SAFE = re.compile(r"[^A-Za-z0-9 ._()\-]+")


@register
class LocalPlans(PlanProvider):
    id = "local"
    name = "prov.local.name"
    description = "prov.local.desc"
    capabilities = frozenset({"upload", "manual"})
    default_enabled = True

    @property
    def folder(self) -> Path:
        return self.settings.data_dir / "plans"

    def health(self) -> Health:
        return Health(OK, "prov.local.h.ok", {"n": len(self.list())})

    def _files(self) -> list[Path]:
        if not self.folder.is_dir():
            return []
        return [p for p in self.folder.iterdir() if p.suffix.lower() in (".lnmpln", ".pln", ".json")]

    def _load(self, p: Path) -> dict | None:
        try:
            if p.suffix.lower() == ".json":
                return json.loads(p.read_text(encoding="utf-8"))
            return parse_plan(p.name, p.read_bytes())
        except (OSError, ValueError):
            return None

    def list(self) -> list[dict]:
        out = []
        for p in sorted(self._files(), key=lambda p: p.stat().st_mtime, reverse=True):
            plan = self._load(p)
            if plan:
                out.append(summary(p.name, p.name, p.stat().st_mtime, plan))
        return out

    def get(self, key: str) -> dict | None:
        p = self._path(key)
        return self._load(p) if p and p.is_file() else None

    def _path(self, key: str) -> Path | None:
        if not key or "/" in key or "\\" in key or key.startswith("."):
            return None
        return self.folder / key

    # ---- writing -------------------------------------------------------------------------------
    def _unique(self, name: str) -> Path:
        self.folder.mkdir(parents=True, exist_ok=True)
        stem, ext = os.path.splitext(_SAFE.sub("_", name).strip(" ._") or "plan")
        p, n = self.folder / f"{stem}{ext}", 2
        while p.exists():
            p, n = self.folder / f"{stem} ({n}){ext}", n + 1
        return p

    def add_upload(self, filename: str, data: bytes) -> tuple[str, dict]:
        plan = parse_plan(filename, data)          # validates; raises PlanError
        p = self._unique(os.path.basename(filename))
        p.write_bytes(data)
        return p.name, plan

    def add_manual(self, plan: dict) -> str:
        if plan.get("format") != "manual" or len(plan.get("wpts") or []) < 2:
            raise PlanError("invalid manual plan")
        p = self._unique(f"{plan['dep']}-{plan['arr']} {time.strftime('%Y%m%d-%H%M%S')}.json")
        p.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
        return p.name

    def delete(self, key: str) -> bool:
        p = self._path(key)
        if p and p.is_file():
            p.unlink()
            return True
        return False
