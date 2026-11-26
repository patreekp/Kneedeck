import json
import socket

from fastapi.testclient import TestClient

from kneedeck import __version__
from kneedeck.__main__ import free_port
from kneedeck.app import create_app
from kneedeck.config import load_settings
from kneedeck.discovery import DiscoveryResponder, probe


def test_discovery_answers_a_probe():
    r = DiscoveryResponder(http_port=7599, udp_port=0, host="127.0.0.1")   # any free UDP port
    r.start()
    try:
        found = probe(timeout=1.0, udp_port=r.port, target="127.0.0.1")
    finally:
        r.stop()
    assert len(found) == 1
    assert found[0]["app"] == "kneedeck" and found[0]["port"] == 7599 and found[0]["version"] == __version__
    assert found[0]["address"] == "127.0.0.1"


def test_discovery_ignores_other_packets():
    r = DiscoveryResponder(http_port=7599, udp_port=0, host="127.0.0.1")
    r.start()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(0.5)
    try:
        s.sendto(b"HELLO", ("127.0.0.1", r.port))
        try:
            s.recvfrom(512)
            answered = True
        except TimeoutError:
            answered = False
    finally:
        s.close()
        r.stop()
    assert not answered


def test_free_port_skips_a_busy_one():
    busy = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    busy.bind(("", 0))
    busy.listen(1)
    port = busy.getsockname()[1]
    try:
        assert free_port("0.0.0.0", port) not in (0, port)
    finally:
        busy.close()


def test_qr_svg(tmp_path):
    c = TestClient(create_app(load_settings(data_dir=tmp_path)))
    r = c.get("/api/config/qr.svg", params={"text": "http://192.168.1.10:7520/"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml") and b"<svg" in r.content
    assert c.get("/api/config/qr.svg", params={"text": "x" * 300}).status_code == 422


def test_answer_is_small_json():
    from kneedeck.discovery import answer
    d = json.loads(answer(7520))
    assert set(d) == {"app", "version", "port", "name"} and len(answer(7520)) < 512


def test_server_waits_for_its_port_instead_of_moving():
    from kneedeck.__main__ import wait_port
    busy = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    busy.bind(("", 0))
    busy.listen(1)
    port = busy.getsockname()[1]
    try:
        assert wait_port("0.0.0.0", port, seconds=1) is False
    finally:
        busy.close()
    assert wait_port("0.0.0.0", port, seconds=1) is True
