import json
import struct
import urllib.request

import pytest
from test_p3c_agent import live_server  # noqa: F401 - the fixture is used by name

from kneedeck.agent import live as lv
from kneedeck.agent import simconnect as sc
from kneedeck.agent.core import Agent


def block(lat=36.69, lon=3.19, alt=2500.4, agl=1800, hdg=365.2, trk=92, gs=150.6, ias=140, vs=-500.2, ground=0.0,
          title=b"TBM 930 Asobo"):
    return struct.pack("<10d", lat, lon, alt, agl, hdg, trk, gs, ias, vs, ground) + title.ljust(sc.TITLE_LEN, b"\0")


def test_parse_data():
    st = sc.parse_data(block())
    assert st == {"lat": 36.69, "lon": 3.19, "alt": 2500, "agl": 1800, "hdg": 5.2, "trk": 92.0, "gs": 151, "ias": 140,
                  "vs": -500, "on_ground": False, "aircraft": "TBM 930 Asobo"}
    assert sc.parse_data(block(ground=1.0))["on_ground"] is True
    assert len(block()) == sc.data_size()
    assert not sc.in_flight(sc.parse_data(block(lat=0, lon=0))) and sc.in_flight(st)


def test_find_dll(tmp_path, monkeypatch):
    monkeypatch.setattr(sc, "_lnm_dirs", lambda: [tmp_path / "Little Navmap"])
    monkeypatch.delenv("KNEEDECK_SIMCONNECT_DLL", raising=False)
    monkeypatch.delenv("MSFS_SDK", raising=False)
    monkeypatch.setattr(sc.Path, "is_file", lambda p: str(p).startswith(str(tmp_path)) and p.exists())
    assert sc.find_dll() is None
    (tmp_path / "Little Navmap").mkdir()
    (tmp_path / "Little Navmap" / "SimConnect.dll").write_bytes(b"x")
    (tmp_path / "Little Navmap" / "SimConnect_msfs_2020.dll").write_bytes(b"x")
    assert sc.find_dll().name == "SimConnect_msfs_2020.dll"          # the MSFS 2020 one first
    mine = tmp_path / "mine.dll"
    mine.write_bytes(b"x")
    assert sc.find_dll(str(mine)) == mine                             # chosen in the tray menu


@pytest.mark.skipif(sc.find_dll() is None, reason="no SimConnect.dll on this machine")
def test_real_dll_loads():
    s = sc.SimConnect(sc.find_dll())
    assert s.connect() in (True, False)          # False while MSFS is not running; never an exception
    s.close()


class FakeSim:
    """Stands in for SimConnect: scripted poll() results; an exception instance is raised."""
    def __init__(self, script, up=True):
        self.script, self.up, self.closed = list(script), up, False

    def connect(self):
        return self.up

    def poll(self):
        x = self.script.pop(0) if self.script else None
        if isinstance(x, Exception):
            raise x
        return x

    def close(self):
        self.closed = True


def link(url, sim):
    return lv.LiveLink(Agent(server=url), source_factory=lambda _p: sim)


def test_pushes_to_the_server(live_server):  # noqa: F811
    url, _ = live_server
    sim = FakeSim([None, sc.parse_data(block(lat=0, lon=0)), sc.parse_data(block())])
    ln = link(url, sim)
    ln._step()                                   # connects; nothing yet
    assert ln.state == "menu"
    ln._step()                                   # in the MSFS menus: position 0,0 -> not sent
    assert ln.state == "menu"
    assert ln._step() == lv.OFF_PAUSE and ln.state == "off"           # Live module off on the server
    req = urllib.request.Request(url + "/api/config/modules/live", data=b'{"enabled": true}', method="PUT",
                                 headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req).read()
    sim.script.append(sc.parse_data(block(alt=3000)))
    ln._step()
    assert ln.state == "sending" and ln.sent == 1
    st = json.loads(urllib.request.urlopen(url + "/api/live").read())["state"]
    assert st["src"] == ln.host and st["alt"] == 3000 and st["aircraft"] == "TBM 930 Asobo"


def test_waits_for_the_sim_and_reconnects(live_server, monkeypatch):  # noqa: F811
    url, _ = live_server
    sim = FakeSim([], up=False)
    ln = link(url, sim)
    assert ln._step() == lv.RETRY_SIM and ln.state == "waiting"
    sim.up = True
    sim.script = [sc.SimError("the simulator was closed")]
    ln._step()                                   # connects, then reads "quit" -> closed, waiting again
    assert ln.state == "waiting" and ln._src is None and sim.closed
    ln._step()                                   # connected again, nothing in the queue
    assert ln._src is sim
    monkeypatch.setattr(lv.time, "time", lambda: ln._since + lv.SILENT + 1)
    ln._step()                                   # silent too long -> reconnect
    assert ln._src is None and ln.state == "waiting"


def test_no_dll(live_server, monkeypatch):  # noqa: F811
    monkeypatch.setattr(lv, "find_dll", lambda _p=None: None)
    ln = lv.LiveLink(Agent(server=live_server[0]))
    ln._step()
    assert ln.state == "no_dll" and "SimConnect.dll" in ln.text()
