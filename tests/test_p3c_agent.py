import os
import socket
import sqlite3
import threading
import time

import pytest
import uvicorn
from conftest import LNMPLN, PLN, make_lnm_db

from kneedeck.agent.core import Agent, AgentError, snapshot
from kneedeck.app import create_app
from kneedeck.config import load_settings


@pytest.fixture
def live_server(tmp_path):
    """A real Kneedeck server on a free port, in a thread."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    data = tmp_path / "server-data"
    server = uvicorn.Server(uvicorn.Config(create_app(load_settings(data_dir=data)), host="127.0.0.1", port=port,
                                           log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}", data
    server.should_exit = True
    t.join(5)


@pytest.fixture
def sim_pc(isolated_machine):
    """A fake sim PC: LNM databases in %APPDATA%, plans in Documents\\Little Navmap Files."""
    d = isolated_machine / "ABarthel" / "little_navmap_db"
    d.mkdir(parents=True)
    make_lnm_db(d / "little_navmap_msfs.sqlite")
    con = sqlite3.connect(d / "little_navmap_logbook.sqlite")
    con.execute("create table logbook (logbook_id integer, departure_ident text)")
    con.commit()
    con.close()
    plans = isolated_machine / "Documents" / "Little Navmap Files"
    (plans / "Africa").mkdir(parents=True)
    (plans / "Africa" / "LIRA to DTTA.lnmpln").write_bytes(LNMPLN)
    (plans / "DTTA to LIRA.pln").write_bytes(PLN)
    (plans / "notes.txt").write_text("ignored")
    return d, plans


def test_first_sync_sends_everything_then_only_changes(live_server, sim_pc):
    url, data = live_server
    _, plans = sim_pc
    agent = Agent(server=url)
    sent = agent.sync_once()
    names = sorted(r.split(":")[0] for r in sent)
    assert names == ["little_navmap_logbook.sqlite", "little_navmap_msfs.sqlite", "plans/DTTA to LIRA.pln",
                     "plans/LIRA to DTTA.lnmpln"]
    assert (data / "sync" / "little_navmap_msfs.sqlite").is_file()
    assert agent.sync_once() == []                                # nothing changed
    p = plans / "DTTA to LIRA.pln"
    os.utime(p, (time.time() + 120, time.time() + 120))           # user saves the plan again
    assert [r.split(":")[0] for r in agent.sync_once()] == ["plans/DTTA to LIRA.pln"]
    assert agent.status.connected and agent.status.error is None and agent.status.last_sync


def test_server_uses_what_the_agent_sent(live_server, sim_pc):
    url, _ = live_server
    Agent(server=url).sync_once()
    import json
    import urllib.request
    apt = json.loads(urllib.request.urlopen(url + "/api/apt/TEST").read())
    assert apt["source"] == "lnm"
    plan = json.loads(urllib.request.urlopen(url + "/api/plan").read())
    assert plan["plan"] is not None


def test_snapshot_while_the_database_is_in_use(tmp_path):
    src = make_lnm_db(tmp_path / "live.sqlite")
    writer = sqlite3.connect(src)
    writer.execute("pragma journal_mode=wal")
    writer.execute("insert into airport (airport_id, ident) values (99, 'WALX')")
    writer.commit()
    writer.execute("begin")                                       # an open transaction, like LNM working
    writer.execute("insert into airport (airport_id, ident) values (100, 'NOPE')")
    snapshot(src, tmp_path / "copy.sqlite")
    writer.rollback()
    writer.close()
    con = sqlite3.connect(tmp_path / "copy.sqlite")
    idents = {r[0] for r in con.execute("select ident from airport")}
    con.close()
    assert "WALX" in idents and "NOPE" not in idents              # committed data in, uncommitted out


def test_pin_and_unreachable_server(live_server, sim_pc):
    url, _ = live_server
    import json
    import urllib.request
    req = urllib.request.Request(url + "/api/config/pin", data=json.dumps({"new": "4321"}).encode(), method="PUT",
                                 headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req).read()
    with pytest.raises(AgentError, match="PIN"):
        Agent(server=url).sync_once()
    assert Agent(server=url, pin="4321").sync_once()
    with pytest.raises(AgentError, match="not reachable"):
        Agent(server="http://127.0.0.1:9").sync_once()


def test_sync_now_from_the_config_page(live_server, sim_pc):
    url, _ = live_server
    import urllib.request
    agent = Agent(server=url)
    agent.sync_once()
    urllib.request.urlopen(urllib.request.Request(url + "/api/sync/request", method="POST")).read()
    assert agent.heartbeat()["sync_now"] is True
