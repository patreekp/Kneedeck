"""Builds provider instances from config.yaml and answers "who serves this request".

config.yaml:
    providers:
      navdata:                 # list order = priority
        - id: lnm
          enabled: true
          options: {db_path: ...}
        - id: ourairports
          enabled: true
"""

from __future__ import annotations

import logging
import threading
import time
from typing import TYPE_CHECKING, Any

from ..schema import ValidationError, coerce
from .base import ERROR, KINDS, Health, Provider, available, secret_env_name

if TYPE_CHECKING:
    from ..config import Settings

log = logging.getLogger(__name__)


class ProviderManager:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._lock = threading.RLock()
        self._instances: dict[str, list[Provider]] = {k: [] for k in KINDS}
        self._errors: dict[tuple[str, str], str] = {}
        self._tasks: dict[tuple[str, str], dict] = {}   # (kind, id) -> {action, running, message, error, started}
        self.reload()

    # ---- background actions (e.g. "download") -----------------------------------------------
    def run_action(self, kind: str, pid: str, action: str) -> dict:
        cls = available(kind).get(pid)
        if cls is None or action not in [a[0] for a in cls.actions]:
            raise KeyError(f"{kind}/{pid}/{action}")
        key = (kind, pid)
        with self._lock:
            cur = self._tasks.get(key)
            if cur and cur["running"]:
                return dict(cur)
            prov = next((p for p in self._instances[kind] if p.id == pid), None)
            if prov is None:   # actions also work on a disabled provider (e.g. download before enabling)
                prov = cls(self._entry_options(kind, pid), self.settings)
            task = {"action": action, "running": True, "message": "", "params": {}, "error": None,
                    "started": time.time()}
            self._tasks[key] = task

        def progress(msg: str, **params) -> None:
            task["message"], task["params"] = msg, params

        def work() -> None:
            try:
                res = prov.run_action(action, progress) or ""
                task["message"], task["params"] = res if isinstance(res, tuple) else (res, {})
            except Exception as ex:
                log.exception("action %s on %s/%s failed", action, kind, pid)
                task["error"] = str(ex) or ex.__class__.__name__
            finally:
                task["running"] = False
                self.reload(kind)   # pick up new data

        threading.Thread(target=work, name=f"action-{kind}-{pid}", daemon=True).start()
        return dict(task)

    def task(self, kind: str, pid: str) -> dict | None:
        t = self._tasks.get((kind, pid))
        return dict(t) if t else None

    def _entry_options(self, kind: str, pid: str) -> dict:
        return next((e.get("options") or {} for e in self.entries(kind) if e["id"] == pid), {})

    # ---- configuration ---------------------------------------------------------------------
    def entries(self, kind: str) -> list[dict]:
        """Configured entries for `kind` in priority order, plus available providers not yet configured
        (appended, with their default enabled state)."""
        configured = [dict(e) for e in (self.settings.config.get("providers") or {}).get(kind) or []
                      if isinstance(e, dict) and e.get("id") in available(kind)]
        seen = {e["id"] for e in configured}
        for pid, cls in available(kind).items():
            if pid not in seen:
                configured.append({"id": pid, "enabled": bool(cls.default_on(self.settings)) and not cls.phase,
                                   "options": {}})
        return configured

    def set_entries(self, kind: str, entries: list[dict]) -> None:
        """Save the ordered list for `kind`. Each entry: {id, enabled, options, secrets?}.
        Raises ValidationError with errors keyed "<id>.<field>"."""
        avail = available(kind)
        clean, errors, secrets = [], {}, {}
        for e in entries:
            cls = avail.get(e.get("id"))
            if cls is None:
                continue
            try:
                opts = coerce([f for f in cls.fields if f.type != "secret"], e.get("options") or {})
            except ValidationError as ve:
                errors.update({f"{cls.id}.{k}": v for k, v in ve.errors.items()})
                continue
            enabled = bool(e.get("enabled")) and not cls.phase
            clean.append({"id": cls.id, "enabled": enabled, "options": opts})
            for f in cls.fields:
                if f.type == "secret" and f.key in (e.get("secrets") or {}):
                    secrets[secret_env_name(cls, f.key)] = e["secrets"][f.key] or None
        if errors:
            raise ValidationError(errors)
        if secrets:
            self.settings.set_secrets(secrets)
        self.settings.config.setdefault("providers", {})[kind] = clean
        self.settings.save()
        self.reload(kind)

    # ---- instances -------------------------------------------------------------------------
    def reload(self, kind: str | None = None) -> None:
        with self._lock:
            for k in [kind] if kind else KINDS:
                for p in self._instances[k]:
                    try:
                        p.close()
                    except Exception:
                        log.exception("closing provider %s/%s", k, p.id)
                self._instances[k] = []
                for e in self.entries(k):
                    if not e.get("enabled"):
                        continue
                    cls = available(k)[e["id"]]
                    try:
                        self._instances[k].append(cls(e.get("options") or {}, self.settings))
                        self._errors.pop((k, cls.id), None)
                    except Exception as ex:
                        log.exception("starting provider %s/%s", k, cls.id)
                        self._errors[(k, cls.id)] = str(ex) or ex.__class__.__name__

    def active(self, kind: str, capability: str | None = None) -> list[Provider]:
        with self._lock:
            return [p for p in self._instances[kind] if capability is None or capability in p.capabilities]

    def first(self, kind: str, method: str, *args: Any, capability: str | None = None, **kwargs: Any) -> Any:
        """Call `method` on active providers in priority order; return the first real answer
        (None and empty lists/dicts mean "don't know": ask the next one). A provider that raises is skipped."""
        for p in self.active(kind, capability):
            fn = getattr(p, method, None)
            if fn is None:
                continue
            try:
                result = fn(*args, **kwargs)
            except Exception:
                log.exception("provider %s/%s.%s failed", kind, p.id, method)
                continue
            if result is not None and not (isinstance(result, (list, dict, tuple)) and not result):
                return result
        return None

    def health(self, kind: str, pid: str) -> Health | None:
        if (kind, pid) in self._errors:
            return Health(ERROR, self._errors[(kind, pid)])
        for p in self.active(kind):
            if p.id == pid:
                try:
                    return p.health()
                except Exception as ex:
                    return Health(ERROR, str(ex) or ex.__class__.__name__)
        return None   # disabled

    # ---- description for the configuration page ---------------------------------------------
    def describe(self, kind: str) -> list[dict]:
        out = []
        for e in self.entries(kind):
            cls = available(kind)[e["id"]]
            h = self.health(kind, cls.id) if e.get("enabled") else None
            out.append({
                "id": cls.id,
                "name": cls.name,
                "description": cls.description,
                "enabled": bool(e.get("enabled")),
                "phase": cls.phase,
                "capabilities": sorted(cls.capabilities),
                "fields": [f.to_json() for f in cls.fields],
                "options": _with_defaults(cls, e.get("options") or {}),
                "secrets": {f.key: {"set": bool(self.settings.secret(secret_env_name(cls, f.key))),
                                    "locked": self.settings.env_locked(secret_env_name(cls, f.key))}
                            for f in cls.fields if f.type == "secret"},
                "health": h.to_json() if h else None,
                "actions": [list(a) for a in cls.actions],
                "task": self.task(kind, cls.id),
            })
        return out


def _with_defaults(cls: type[Provider], options: dict) -> dict:
    """Options as the page should show them: saved values, defaults for the rest."""
    out = {f.key: f.default for f in cls.fields if f.type != "secret"}
    out.update({k: v for k, v in options.items() if k in out})
    return out
