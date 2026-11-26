"""Declarative settings fields. Providers, modules and the general section describe their settings with
`Field`s; the configuration page renders forms from them and the server validates input with them."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

TYPES = ("text", "int", "float", "bool", "select", "path", "url", "secret")


@dataclass(frozen=True)
class Field:
    key: str
    type: str = "text"
    label: str = ""            # i18n key or plain text
    default: Any = None
    help: str = ""             # i18n key or plain text
    options: tuple = ()        # for "select": tuple of (value, label)
    required: bool = False

    def __post_init__(self):
        if self.type not in TYPES:
            raise ValueError(f"unknown field type {self.type!r}")

    def to_json(self) -> dict:
        d = asdict(self)
        d["options"] = [list(o) for o in self.options]
        if self.type == "secret":
            d["default"] = None
        return d


@dataclass
class ValidationError(Exception):
    errors: dict = field(default_factory=dict)   # key -> message


def coerce(fields: list[Field], values: dict, partial: bool = False) -> dict:
    """Validate and convert `values` against `fields`. Unknown keys are dropped.
    With `partial`, missing keys are left out instead of defaulted."""
    out, errors = {}, {}
    for f in fields:
        if f.key not in values or values[f.key] is None or values[f.key] == "":
            if partial and f.key not in values:
                continue
            if f.required:
                errors[f.key] = "required"
            elif f.type != "secret":
                out[f.key] = f.default
            continue
        v = values[f.key]
        try:
            if f.type == "int":
                v = int(v)
            elif f.type == "float":
                v = float(v)
            elif f.type == "bool":
                v = v if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes", "on")
            elif f.type == "select":
                allowed = [o[0] for o in f.options]
                if v not in allowed:
                    raise ValueError(f"must be one of {allowed}")
            else:
                v = str(v).strip()
        except (TypeError, ValueError) as e:
            errors[f.key] = str(e) or "invalid"
            continue
        out[f.key] = v
    if errors:
        raise ValidationError(errors)
    return out


def defaults(fields: list[Field]) -> dict:
    return {f.key: f.default for f in fields if f.type != "secret"}
