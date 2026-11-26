"""Command line entry point: `kneedeck server` or `kneedeck agent` (DESIGN.md §3.1)."""

import argparse
import logging
import os
import socket
import sys
import time
from pathlib import Path

from . import __version__
from .config import load_settings

log = logging.getLogger("kneedeck")
PORT_TRIES = 10


def free_port(host: str, port: int) -> int:
    """`port` if free, else the next free one (up to PORT_TRIES); 0 if none."""
    for p in range(port, port + PORT_TRIES):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((host if host != "0.0.0.0" else "", p))
            except OSError:
                continue
            return p
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="kneedeck", description="Tablet companion for flight simulators.")
    parser.add_argument("--version", action="version", version=f"kneedeck {__version__}")
    sub = parser.add_subparsers(dest="mode")

    srv = sub.add_parser("server", help="run the Kneedeck server (default)")
    srv.add_argument("--host", help="address to listen on (default from config, 0.0.0.0)")
    srv.add_argument("--port", type=int, help="port to listen on (default from config)")
    srv.add_argument("--data", help="data directory (default: KNEEDECK_DATA or the platform default)")
    srv.add_argument("--no-discovery", action="store_true", help="do not answer LAN discovery (UDP 47520)")

    tp = sub.add_parser("tray", help="desktop mode: server + icon in the system tray (the Windows .exe)")
    tp.add_argument("--data", help="data directory")

    ag = sub.add_parser("agent", help="on the sim PC: send Little Navmap data and plans to a Kneedeck server")
    ag.add_argument("--server", help="server address, e.g. http://192.168.1.20:7520 (default: found on the LAN)")
    ag.add_argument("--pin", help="server PIN, if it has one (or KNEEDECK_AGENT_PIN)")
    ag.add_argument("--plans", action="append", help="extra plan folder (repeatable)")
    ag.add_argument("--once", action="store_true", help="one sync, print what was sent, exit")
    ag.add_argument("--tray", action="store_true", help="run with an icon in the system tray")
    ag.add_argument("--no-live", action="store_true", help="don't read the simulator (live link)")
    ag.add_argument("--no-charts", action="store_true", help="don't make charts with amdbgen for the server")
    ag.add_argument("--simconnect", help="path of SimConnect.dll (default: found in Little Navmap or the MSFS SDK)")
    ag.add_argument("--data", help="data directory (agent settings and log)")

    args = parser.parse_args(argv)
    frozen = getattr(sys, "frozen", False)
    if not args.mode and frozen and "agent" in Path(sys.executable).stem.lower():
        from .agent import tray as agent_tray       # "Kneedeck Agent.exe"
        return agent_tray.run()
    mode = args.mode or ("tray" if frozen else "server")   # "Kneedeck.exe" opens in the tray

    if mode == "tray":
        from . import tray
        return tray.run(getattr(args, "data", None))

    if mode == "agent":
        return run_agent(args)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = load_settings(data_dir=getattr(args, "data", None))
    return run_server(settings, host=getattr(args, "host", None), port=getattr(args, "port", None),
                      discovery=not getattr(args, "no_discovery", False))


def run_agent(args) -> int:
    from .agent.core import Agent, AgentError

    if args.tray:
        from .agent import tray as agent_tray
        return agent_tray.run(args.data)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    agent = Agent(server=args.server, pin=args.pin, extra_plan_folders=args.plans)
    if args.once:
        try:
            report = agent.sync_once()
        except AgentError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        print("\n".join(report) or "everything already on the server")
        return 0
    live = None
    if not args.no_live:
        import threading

        from .agent.live import LiveLink
        live = LiveLink(agent, lambda: args.simconnect)
        threading.Thread(target=live.run, name="kneedeck-agent-live", daemon=True).start()
    if not args.no_charts:
        import threading

        from .agent.charts import ChartWorker
        threading.Thread(target=ChartWorker(agent).run, name="kneedeck-agent-charts", daemon=True).start()
    try:
        agent.run()
    except KeyboardInterrupt:
        agent.stop()
        if live:
            live.stop()
    return 0


def wait_port(host: str, port: int, seconds: float = 15) -> bool:
    """True when `port` is free, waiting up to `seconds` (e.g. the previous container still releasing it)."""
    end = time.time() + seconds
    while True:
        if free_port(host, port) == port:
            return True
        if time.time() > end:
            return False
        time.sleep(0.5)


def run_server(settings, host=None, port=None, discovery=True, on_ready=None, port_fallback=False) -> int:
    """Start discovery and the HTTP server (blocks). Used by the command line and by the tray app.
    `port_fallback` (desktop app only): if the port is busy, take the next free one. A server (Docker,
    command line) keeps its port: the tablets know that address."""
    host = host or settings.host
    wanted = port or settings.port
    if port_fallback:
        port = free_port(host, wanted)
        if not port:
            log.error("ports %s-%s are all busy", wanted, wanted + PORT_TRIES - 1)
            return 1
        if port != wanted:
            log.warning("port %s is busy: using %s", wanted, port)
    else:
        if not wait_port(host, wanted):
            log.error("port %s is busy", wanted)
            return 1
        port = wanted
    settings.port = port

    if discovery and os.environ.get("KNEEDECK_DISCOVERY", "1") != "0":
        from . import discovery as disc
        disc.start(port)

    import uvicorn

    from .app import create_app

    config = uvicorn.Config(create_app(settings), host=host, port=port, log_config=None)
    server = uvicorn.Server(config)
    if on_ready:
        on_ready(server, port)
    server.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
