import pytest
import yaml
from fastapi.testclient import TestClient

from kneedeck.app import create_app
from kneedeck.config import load_settings
from kneedeck.providers.base import ERROR, WARNING, Health, Provider, register, unregister
from kneedeck.schema import Field


class _Base(Provider):
    kind = "navdata"
    default_enabled = True

    def airport(self, icao):
        return None


class Alpha(_Base):
    id = "alpha"
    name = "Alpha"
    fields = (Field("path", "path", "Path", ""), Field("token", "secret", "Token"))
    capabilities = frozenset({"approaches"})

    def airport(self, icao):
        return {"icao": icao, "src": "alpha"} if icao == "LIRA" else None

    def health(self):
        return Health(WARNING, "path missing") if not self.options["path"] else Health("ok")


class Beta(_Base):
    id = "beta"
    name = "Beta"

    def airport(self, icao):
        return {"icao": icao, "src": "beta"}


class Broken(_Base):
    id = "broken"
    name = "Broken"

    def __init__(self, options, settings):
        raise RuntimeError("cannot open")


class Future(_Base):
    id = "future"
    name = "Future"
    phase = "P9"


@pytest.fixture
def providers():
    for c in (Alpha, Beta, Broken, Future):
        register(c)
    yield
    for c in (Alpha, Beta, Broken, Future):
        unregister(c.kind, c.id)


@pytest.fixture
def client(tmp_path, monkeypatch, providers):
    monkeypatch.delenv("KNEEDECK_PIN_HASH", raising=False)
    c = TestClient(create_app(load_settings(data_dir=tmp_path)))
    c.data_dir = tmp_path
    return c


def test_general_saved_and_reloaded(client):
    r = client.put("/api/config/general", json={"language": "it", "unit_weight": "lb"})
    assert r.status_code == 200
    assert r.json()["language"] == "it" and r.json()["unit_fuel"] == "l"
    assert load_settings(client.data_dir).general["unit_weight"] == "lb"
    assert client.get("/api/client").json()["general"]["language"] == "it"


def test_general_rejects_bad_value(client):
    r = client.put("/api/config/general", json={"unit_weight": "stone"})
    assert r.status_code == 422
    assert "unit_weight" in r.json()["detail"]["errors"]


def test_priority_fallback_and_broken_provider(client):
    pm = client.app.state.providers
    assert pm.first("navdata", "airport", "LIRA")["src"] == "alpha"
    assert pm.first("navdata", "airport", "EGLL")["src"] == "beta"      # alpha has no answer -> next
    desc = {p["id"]: p for p in client.get("/api/config").json()["providers"]["navdata"]}
    assert desc["broken"]["health"]["status"] == ERROR                   # did not stop the others
    assert desc["future"]["enabled"] is False and desc["future"]["phase"] == "P9"
    assert desc["alpha"]["health"]["status"] == WARNING


def test_reorder_disable_and_secret(client):
    entries = [
        {"id": "beta", "enabled": True},
        {"id": "alpha", "enabled": True, "options": {"path": "C:/x"}, "secrets": {"token": "s3cret"}},
        {"id": "broken", "enabled": False},
        {"id": "future", "enabled": True},   # announced only: stays off
    ]
    r = client.put("/api/config/providers/navdata", json=entries)
    assert r.status_code == 200
    ids = [p["id"] for p in r.json()]
    assert ids[:2] == ["beta", "alpha"]
    assert client.app.state.providers.first("navdata", "airport", "LIRA")["src"] == "beta"
    alpha = r.json()[1]
    assert alpha["secrets"]["token"]["set"] is True
    # secret in .env, not in config.yaml
    env = (client.data_dir / ".env").read_text()
    cfg = (client.data_dir / "config.yaml").read_text()
    assert "KNEEDECK_NAVDATA_ALPHA_TOKEN=s3cret" in env and "s3cret" not in cfg
    saved = yaml.safe_load(cfg)["providers"]["navdata"]
    assert {e["id"]: e["enabled"] for e in saved} == {"beta": True, "alpha": True, "broken": False, "future": False}
    assert "s3cret" not in client.get("/api/config").text


def test_modules(client):
    mods = {m["id"]: m for m in client.get("/api/config").json()["modules"]}
    assert mods["plan"]["core"] and mods["plan"]["enabled"]
    assert all(not m["phase"] for m in mods.values())                         # every module implemented
    assert not mods["logbook"]["enabled"] and not mods["live"]["enabled"]
    assert mods["tour"]["phase"] == "" and not mods["tour"]["enabled"]       # available, off by default
    assert client.put("/api/config/modules/map", json={"enabled": False}).status_code == 200
    assert "map" not in client.get("/api/client").json()["modules"]
    assert client.put("/api/config/modules/plan", json={"enabled": False}).status_code == 409
    assert client.put("/api/config/modules/tour", json={"enabled": True}).status_code == 200


def test_pin_protects_writes(client):
    assert client.put("/api/config/pin", json={"new": "12"}).status_code == 422
    assert client.put("/api/config/pin", json={"new": "1234"}).json() == {"pin_set": True}
    assert "KNEEDECK_PIN_HASH=pbkdf2_sha256$" in (client.data_dir / ".env").read_text()
    assert client.get("/api/config").status_code == 200                       # reading stays open
    assert client.put("/api/config/general", json={"theme": "light"}).status_code == 401
    ok = {"X-Kneedeck-Pin": "1234"}
    assert client.put("/api/config/general", json={"theme": "light"}, headers=ok).status_code == 200
    assert client.post("/api/config/check-pin", headers={"X-Kneedeck-Pin": "9999"}).status_code == 401
    assert client.put("/api/config/pin", json={"current": "0000", "new": ""}).status_code == 401
    assert client.put("/api/config/pin", json={"current": "1234", "new": ""}).json() == {"pin_set": False}
    assert client.put("/api/config/general", json={"theme": "dark"}).status_code == 200


def test_env_file_keeps_other_lines(client):
    p = client.data_dir / ".env"
    p.write_text("# my notes\nCARTO_API_KEY=abc\n", encoding="utf-8")
    client.app.state.settings.set_secrets({"X_TEST": "1"})
    text = p.read_text()
    assert "# my notes" in text and "CARTO_API_KEY=abc" in text and "X_TEST=1" in text
    client.app.state.settings.set_secrets({"X_TEST": None})
    assert "X_TEST" not in p.read_text()


def test_config_page_served(client):
    r = client.get("/config")
    assert r.status_code == 200 and "/js/config.js" in r.text
    assert client.get("/js/config.js").status_code == 200
    assert client.get("/i18n/it.json").json()["cfg.title"] == "Configurazione"
