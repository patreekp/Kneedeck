from fastapi.testclient import TestClient

from kneedeck import __version__
from kneedeck.app import create_app
from kneedeck.config import load_settings, read_env_file


def make_client(tmp_path):
    return TestClient(create_app(load_settings(data_dir=tmp_path)))


def test_health(tmp_path):
    r = make_client(tmp_path).get("/api/health")
    assert r.status_code == 200
    assert r.json()["name"] == "kneedeck"
    assert r.json()["version"] == __version__


def test_static_pages(tmp_path):
    c = make_client(tmp_path)
    assert "Kneedeck" in c.get("/").text
    assert "Configuration" in c.get("/config").text


def test_settings_precedence(tmp_path, monkeypatch):
    (tmp_path / "config.yaml").write_text("server:\n  port: 8000\ngeneral:\n  language: it\n", encoding="utf-8")
    (tmp_path / ".env").write_text('KNEEDECK_PORT=8100\nCARTO_API_KEY="abc"\n# comment\n', encoding="utf-8")
    monkeypatch.delenv("KNEEDECK_PORT", raising=False)
    monkeypatch.delenv("CARTO_API_KEY", raising=False)
    s = load_settings(data_dir=tmp_path)
    assert s.port == 8100            # .env beats config.yaml
    assert s.language == "it"
    assert s.secret("CARTO_API_KEY") == "abc"

    monkeypatch.setenv("KNEEDECK_PORT", "8200")
    assert load_settings(data_dir=tmp_path).port == 8200   # environment beats .env


def test_env_reader_ignores_garbage(tmp_path):
    p = tmp_path / ".env"
    p.write_text("\n# x\nNOEQUALS\nA = 1 \nB='two'\n", encoding="utf-8")
    assert read_env_file(p) == {"A": "1", "B": "two"}
