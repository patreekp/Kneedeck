"""Aircraft profiles (P7c): one JSON file per aircraft in `<data>/content/aircraft/<id>.json`, examples shipped in
`kneedeck/examples/aircraft/`. The tablet picks the profile whose keywords appear in the aircraft name of the
simulator or of the plan (or the one chosen by hand) and uses it for the fuel tool, the kneeboard, the checklist
and short runways; climb and descent for the vertical profile."""

from __future__ import annotations

from ..schema import Field, ValidationError, coerce

FUEL_UNITS = (("gal", "US gal"), ("L", "L"), ("lb", "lb"), ("kg", "kg"))
FUEL_TYPES = (("avgas", "Avgas 100LL"), ("jet-a", "Jet A-1"), ("mogas", "Mogas"), ("other", "Other"))

FIELDS = [
    Field("name", "text", "ac.name", required=True),
    Field("match", "text", "ac.match", "", help="ac.match.help"),
    Field("reg", "text", "ac.reg", ""),
    Field("callsign", "text", "ac.callsign", ""),
    Field("checklist", "text", "ac.checklist", "", help="ac.checklist.help"),
    Field("tas", "int", "ac.tas", 0, help="ac.tas.help"),
    Field("ff", "float", "ac.ff", 0.0, help="ac.ff.help"),
    Field("fuel_unit", "select", "ac.fuel_unit", "gal", options=FUEL_UNITS),
    Field("fuel_type", "select", "ac.fuel_type", "avgas", options=FUEL_TYPES),
    Field("capacity", "float", "ac.capacity", 0.0, help="ac.capacity.help"),
    Field("taxi", "float", "ac.taxi", 0.0, help="ac.taxi.help"),
    Field("reserve_min", "int", "ac.reserve_min", 45),
    Field("min_rwy", "int", "ac.min_rwy", 0, help="ac.min_rwy.help"),
    Field("climb_fpm", "int", "ac.climb_fpm", 0, help="ac.climb_fpm.help"),
    Field("climb_kt", "int", "ac.climb_kt", 0, help="ac.climb_kt.help"),
    Field("descent_fpm", "int", "ac.descent_fpm", 0, help="ac.descent_fpm.help"),
    Field("descent_kt", "int", "ac.descent_kt", 0, help="ac.descent_kt.help"),
    Field("notes", "text", "ac.notes", ""),
]
LIMITS = {"tas": 1000, "ff": 10000, "capacity": 100000, "taxi": 10000, "reserve_min": 600, "min_rwy": 20000,
          "climb_fpm": 10000, "climb_kt": 1000, "descent_fpm": 10000, "descent_kt": 1000}


def normalize(values: dict) -> dict:
    """Validate a profile (unknown keys dropped, defaults filled). Raises ValidationError."""
    if not isinstance(values, dict):
        raise ValidationError({"name": "object expected"})
    out = coerce(FIELDS, values)
    errors = {}
    for k, top in LIMITS.items():
        if not 0 <= out[k] <= top:
            errors[k] = f"0 to {top}"
    for k in ("name", "match", "reg", "callsign", "checklist", "notes"):
        if len(out[k]) > 300:
            errors[k] = "too long"
    if errors:
        raise ValidationError(errors)
    return out


def keywords(profile: dict) -> list[str]:
    return [k.strip().lower() for k in (profile.get("match") or "").split(",") if k.strip()]


def matches(profile: dict, aircraft_name: str) -> bool:
    n = (aircraft_name or "").lower()
    return bool(n) and any(k in n for k in keywords(profile))
