"""Settings, data directory and secrets (DESIGN.md §3.5).

Precedence, highest first: environment variables, `<data>/.env`, `<data>/config.yaml`, defaults.
Secrets (API keys, PIN hash) live only in the environment or in `<data>/.env`, never in config.yaml.
"""

from __future__ import annotations

import os
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from ..schema import Field, coerce, defaults

DEFAULT_PORT = 7520
APP_DIR_NAME = "Kneedeck"
_WRITE_LOCK = threading.Lock()

# The "General" section of the configuration page (DESIGN.md §3.6).
GENERAL_FIELDS = [
    Field("language", "select", "cfg.general.language", "en", options=(("en", "English"), ("it", "Italiano"))),
    Field("theme", "select", "cfg.general.theme", "dark", options=(("dark", "cfg.theme.dark"), ("light", "cfg.theme.light"))),
    Field("unit_weight", "select", "cfg.units.weight", "kg", options=(("kg", "kg"), ("lb", "lb"))),
    Field("unit_fuel", "select", "cfg.units.fuel", "l",
          options=(("l", "L"), ("gal", "US gal"), ("kg", "kg"), ("lb", "lb"))),
    Field("unit_pressure", "select", "cfg.units.pressure", "hpa", options=(("hpa", "hPa"), ("inhg", "inHg"))),
    Field("unit_altitude", "select", "cfg.units.altitude", "ft", options=(("ft", "ft"), ("m", "m"))),
    Field("unit_distance", "select", "cfg.units.distance", "nm", options=(("nm", "NM"), ("km", "km"))),
    Field("unit_speed", "select", "cfg.units.speed", "kt", options=(("kt", "kt"), ("kmh", "km/h"))),
    Field("unit_temperature", "select", "cfg.units.temperature", "c", options=(("c", "°C"), ("f", "°F"))),
    Field("terrain_margin", "int", "cfg.general.terrain_margin", 1000, help="cfg.general.terrain_margin.help"),
    Field("safe_corridor", "int", "cfg.general.safe_corridor", 5, help="cfg.general.safe_corridor.help"),
]


def default_data_dir() -> Path:
    """Platform default for the data directory."""
    if os.path.isdir("/data") and not sys.platform.startswith("win"):
        return Path("/data")  # Docker volume
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / APP_DIR_NAME
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "kneedeck"


def read_env_file(path: Path) -> dict[str, str]:
    """Minimal .env reader: KEY=VALUE lines, # comments, optional quotes."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def _write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _env_value(v: str) -> str:
    return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"' if any(c in v for c in " #'\"") else v


@dataclass
class Settings:
    data_dir: Path
    host: str = "0.0.0.0"
    port: int = DEFAULT_PORT
    config: dict = field(default_factory=dict)   # full config.yaml content
    secrets: dict = field(default_factory=dict)  # values from <data>/.env (the environment is read live)

    # ---- general section -------------------------------------------------------------------
    @property
    def general(self) -> dict:
        g = defaults(GENERAL_FIELDS)
        g.update({k: v for k, v in (self.config.get("general") or {}).items() if k in g})
        return g

    @property
    def language(self) -> str:
        return self.general["language"]

    # ---- secrets -----------------------------------------------------------------------------
    def secret(self, name: str) -> str | None:
        """Environment first (e.g. docker-compose), then <data>/.env."""
        return os.environ.get(name) or self.secrets.get(name) or None

    @staticmethod
    def env_locked(name: str) -> bool:
        """True when the value comes from the real environment: the configuration page can't change it."""
        return bool(os.environ.get(name))

    def set_secrets(self, values: dict[str, str | None]) -> None:
        """Write secrets to <data>/.env (None or "" removes). Other lines and comments are kept."""
        locked = [k for k in values if self.env_locked(k)]
        if locked:
            raise PermissionError(f"set in the environment, cannot be changed here: {', '.join(locked)}")
        path = self.data_dir / ".env"
        with _WRITE_LOCK:
            lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
            pending = dict(values)
            out = []
            for line in lines:
                key = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else None
                if key in pending:
                    v = pending.pop(key)
                    if v:
                        out.append(f"{key}={_env_value(v)}")
                    continue
                out.append(line)
            out += [f"{k}={_env_value(v)}" for k, v in pending.items() if v]
            _write_atomic(path, "\n".join(out) + "\n")
        for k, v in values.items():
            if v:
                self.secrets[k] = v
            else:
                self.secrets.pop(k, None)

    # ---- config.yaml -------------------------------------------------------------------------
    def save(self) -> None:
        with _WRITE_LOCK:
            _write_atomic(self.data_dir / "config.yaml",
                          "# Kneedeck settings. Edited by the configuration page; secrets are in .env\n"
                          + yaml.safe_dump(self.config, sort_keys=False, allow_unicode=True))

    def update_general(self, values: dict) -> dict:
        g = self.general
        g.update(coerce(GENERAL_FIELDS, values, partial=True))
        self.config["general"] = g
        self.save()
        return g


def load_settings(data_dir: str | os.PathLike | None = None) -> Settings:
    data = Path(data_dir or os.environ.get("KNEEDECK_DATA") or default_data_dir())
    data.mkdir(parents=True, exist_ok=True)

    cfg_path = data / "config.yaml"
    config = {}
    if cfg_path.is_file():
        config = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}

    s = Settings(data_dir=data, config=config, secrets=read_env_file(data / ".env"))
    server = config.get("server") or {}
    s.host = s.secret("KNEEDECK_HOST") or server.get("host") or "0.0.0.0"
    s.port = int(s.secret("KNEEDECK_PORT") or server.get("port") or DEFAULT_PORT)
    return s
