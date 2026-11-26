"""Flight plan providers (DESIGN.md §6). Each one lists its plans and returns one by key.

Summary dict (list): {key, file, mtime, title, dep, arr, type, cruise}
Plan dict (get): core/plan.py
"""

from __future__ import annotations

from ..base import Provider


class PlanProvider(Provider):
    kind = "plans"

    def list(self) -> list[dict]:
        return []

    def get(self, key: str) -> dict | None:
        return None


def summary(key: str, file: str, mtime: float, plan: dict) -> dict:
    return {"key": key, "file": file, "mtime": int(mtime), "title": plan["title"], "dep": plan["dep"],
            "arr": plan["arr"], "type": plan["type"], "cruise": plan["cruise"], "format": plan["format"]}
