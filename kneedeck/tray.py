"""Desktop mode (the Windows .exe): server in a background thread, icon in the system tray.

Menu: open Kneedeck, configuration, connect a tablet (QR), data folder, start with Windows, quit.
Logs go to <data>/logs/kneedeck.log (a windowed .exe has no console). On the first run the browser
opens the configuration page.
"""

from __future__ import annotations

import contextlib
import logging
import logging.handlers
import os
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

from . import __version__
from .config import load_settings

log = logging.getLogger("kneedeck")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "Kneedeck"


def _setup_logging(data_dir: Path) -> None:
    logs = data_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    h = logging.handlers.RotatingFileHandler(logs / "kneedeck.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [h]
    root.setLevel(logging.INFO)


# ---- start with Windows (per user, HKCU\...\Run) ---------------------------------------------------
def _exe_command() -> str | None:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    return None   # running from source: autostart is offered only for the .exe


def autostart_enabled_named(name: str) -> bool:
    if sys.platform != "win32":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, name)
            return True
    except OSError:
        return False


def set_autostart_named(name: str, on: bool) -> None:
    """Start the running .exe (server or agent) when the user logs in."""
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            cmd = _exe_command()
            if cmd:
                winreg.SetValueEx(k, name, 0, winreg.REG_SZ, cmd)
        else:
            with contextlib.suppress(OSError):
                winreg.DeleteValue(k, name)


def autostart_enabled() -> bool:
    return autostart_enabled_named(RUN_NAME)


def set_autostart(on: bool) -> None:
    set_autostart_named(RUN_NAME, on)


def _open_folder(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(path)   # Explorer on our own data folder
    else:
        subprocess.Popen(["xdg-open", str(path)])


def run(data_dir: str | None = None) -> int:
    settings = load_settings(data_dir=data_dir)
    first_run = not (settings.data_dir / "config.yaml").exists()
    _setup_logging(settings.data_dir)
    log.info("Kneedeck %s (desktop), data in %s", __version__, settings.data_dir)

    import pystray
    from PIL import Image

    from .__main__ import run_server

    state: dict = {"server": None, "port": None, "error": None}
    ready = threading.Event()

    def on_ready(server, port):
        state["server"], state["port"] = server, port
        ready.set()

    def serve():
        try:
            rc = run_server(settings, on_ready=on_ready, port_fallback=True)
            if rc:
                state["error"] = "no free port"
        except Exception as e:   # shown in the tray tooltip and the log
            log.exception("server stopped")
            state["error"] = str(e)
        finally:
            ready.set()

    threading.Thread(target=serve, name="kneedeck-server", daemon=True).start()
    ready.wait(30)

    def url(path: str = "") -> str:
        return f"http://localhost:{state['port']}/{path}"

    def quit_(icon, _item):
        if state["server"]:
            state["server"].should_exit = True
        icon.stop()

    def toggle_autostart(_icon, _item):
        set_autostart(not autostart_enabled())

    icon_file = Path(__file__).resolve().parent / "web" / "icon-192.png"
    title = f"Kneedeck {__version__}" + (f" · :{state['port']}" if state["port"] else f" · {state['error']}")
    menu = pystray.Menu(
        pystray.MenuItem("Open Kneedeck", lambda *_: webbrowser.open(url()), default=True),
        pystray.MenuItem("Configuration", lambda *_: webbrowser.open(url("config"))),
        pystray.MenuItem("Connect a tablet (QR code)", lambda *_: webbrowser.open(url("config#server"))),
        pystray.MenuItem("Open data folder", lambda *_: _open_folder(settings.data_dir)),
        pystray.MenuItem("Start with Windows", toggle_autostart, checked=lambda _i: autostart_enabled(),
                         visible=_exe_command() is not None and sys.platform == "win32"),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit", quit_),
    )
    icon = pystray.Icon("kneedeck", Image.open(icon_file), title, menu)
    if first_run and state["port"] and os.environ.get("KNEEDECK_NO_BROWSER") != "1":
        webbrowser.open(url("config"))
    icon.run()
    return 0 if not state["error"] else 1
