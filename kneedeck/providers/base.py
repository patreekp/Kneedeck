"""Provider plugin base (DESIGN.md §3.2).

A provider is a class with a `kind` (navdata, plans, charts, weather, tiles, terrain, sim), an `id`, a settings
schema and a `health()` check. Kind-specific methods (e.g. `airport(icao)` for navdata) are defined by
each kind's interface in its sub-package. Providers are registered with `@register`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, ClassVar
from collections.abc import Callable

from ..schema import Field, coerce

if TYPE_CHECKING:
    from ..config import Settings

KINDS = ("navdata", "plans", "charts", "weather", "tiles", "terrain", "sim")

OK, WARNING, ERROR = "ok", "warning", "error"


@dataclass
class Health:
    status: str           # ok | warning | error
    message: str = ""     # i18n key (or plain text, e.g. an exception message)
    params: dict = field(default_factory=dict)   # values for the {placeholders} of the message

    def to_json(self) -> dict:
        return {"status": self.status, "message": self.message, "params": self.params}


class Provider:
    kind: ClassVar[str] = ""
    id: ClassVar[str] = ""
    name: ClassVar[str] = ""
    description: ClassVar[str] = ""
    fields: ClassVar[tuple[Field, ...]] = ()
    capabilities: ClassVar[frozenset[str]] = frozenset()
    default_enabled: ClassVar[bool] = False
    phase: ClassVar[str] = ""       # set while a provider is only announced, e.g. "P5"
    # buttons on the configuration page, run in background: ((name, i18n label), ...)
    actions: ClassVar[tuple[tuple[str, str], ...]] = ()

    def __init__(self, options: dict, settings: Settings):
        self.settings = settings
        self.options = coerce([f for f in self.fields if f.type != "secret"], options or {})

    @classmethod
    def default_on(cls, settings: Settings) -> bool:
        """Enabled state before the user configures anything (e.g. on when the data is found)."""
        return cls.default_enabled

    def run_action(self, name: str, progress: Callable[..., None]) -> str | tuple[str, dict]:
        """Run a button action (in a background thread). `progress(key, **params)` reports the state.
        Return the result message (i18n key, optionally with params); raise on failure."""
        raise NotImplementedError(name)

    def secret(self, key: str) -> str | None:
        """Secrets of a provider live in .env as KNEEDECK_<KIND>_<ID>_<KEY> unless the field says otherwise."""
        return self.settings.secret(secret_env_name(self, key))

    def health(self) -> Health:
        return Health(OK)

    def close(self) -> None:
        pass


def secret_env_name(provider: type[Provider] | Provider, key: str) -> str:
    return f"KNEEDECK_{provider.kind}_{provider.id}_{key}".upper().replace("-", "_")


_REGISTRY: dict[str, dict[str, type[Provider]]] = {k: {} for k in KINDS}


def register(cls: type[Provider]) -> type[Provider]:
    if cls.kind not in KINDS:
        raise ValueError(f"{cls.__name__}: unknown provider kind {cls.kind!r}")
    if not cls.id:
        raise ValueError(f"{cls.__name__}: missing id")
    _REGISTRY[cls.kind][cls.id] = cls
    return cls


def unregister(kind: str, pid: str) -> None:
    _REGISTRY[kind].pop(pid, None)


def available(kind: str) -> dict[str, type[Provider]]:
    return dict(_REGISTRY[kind])
