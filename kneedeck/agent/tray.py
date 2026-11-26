"""Kneedeck Agent as a tray app (the "Kneedeck Agent.exe" on the sim PC).

Menu: status, simulator status, sync now, find server, server address, PIN, SimConnect.dll, open Kneedeck,
start with Windows, quit.
The chosen server goes to config.yaml (agent.server), a chosen SimConnect.dll to agent.simconnect_dll,
the PIN to .env (KNEEDECK_AGENT_PIN).
Log: <data>/logs/agent.log
"""

from __future__ import annotations

import contextlib
import logging
import logging.handlers
import sys
import threading
import time
import webbrowser

from .. import __version__
from ..config import load_settings
from .core import PIN_ENV, Agent
from .charts import ChartWorker
from .live import LiveLink

log = logging.getLogger("kneedeck.agent")
RUN_NAME = "Kneedeck Agent"


def _setup_logging(data_dir) -> None:
    logs = data_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    h = logging.handlers.RotatingFileHandler(logs / "agent.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [h]
    root.setLevel(logging.INFO)


# ---- small dialogs (tkinter, one short-lived window each) --------------------------------------------
def _ask_string(title: str, prompt: str, initial: str = "", secret: bool = False) -> str | None:
    import tkinter
    from tkinter import simpledialog
    root = tkinter.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        return simpledialog.askstring(title, prompt, initialvalue=initial, show="*" if secret else None, parent=root)
    finally:
        root.destroy()


def _choose(title: str, items: list[str]) -> int | None:
    import tkinter
    root = tkinter.Tk()
    root.title(title)
    root.attributes("-topmost", True)
    root.resizable(False, False)
    choice: dict = {"i": None}
    lb = tkinter.Listbox(root, width=60, height=min(10, len(items)), font=("Segoe UI", 11))
    for it in items:
        lb.insert("end", it)
    lb.pack(padx=12, pady=12)
    lb.selection_set(0)

    def ok(_e=None):
        sel = lb.curselection()
        choice["i"] = sel[0] if sel else None
        root.destroy()

    lb.bind("<Double-Button-1>", ok)
    tkinter.Button(root, text="OK", width=12, command=ok).pack(pady=(0, 12))
    root.mainloop()
    return choice["i"]


def _message(title: str, text: str) -> None:
    import tkinter
    from tkinter import messagebox
    root = tkinter.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        messagebox.showinfo(title, text, parent=root)
    finally:
        root.destroy()


def run(data_dir: str | None = None) -> int:
    settings = load_settings(data_dir=data_dir)
    _setup_logging(settings.data_dir)
    log.info("Kneedeck Agent %s, data in %s", __version__, settings.data_dir)

    import pystray
    from PIL import Image

    from ..tray import autostart_enabled_named, set_autostart_named

    cfg = settings.config.setdefault("agent", {})
    agent = Agent(server=cfg.get("server") or None, pin=settings.secret(PIN_ENV))
    threading.Thread(target=agent.run, name="kneedeck-agent", daemon=True).start()
    live = LiveLink(agent, lambda: cfg.get("simconnect_dll") or None)
    threading.Thread(target=live.run, name="kneedeck-agent-live", daemon=True).start()
    charts = ChartWorker(agent)
    threading.Thread(target=charts.run, name="kneedeck-agent-charts", daemon=True).start()

    def save_server(url: str | None) -> None:
        agent.server = agent._norm(url) if url else None
        agent.status.server = agent.server
        cfg["server"] = agent.server or ""
        settings.save()
        agent.sync_now()

    def status_text(_item=None) -> str:
        st = agent.status
        if st.busy:
            return "Sending…"
        if st.error:
            return "⚠ " + st.error[:80]
        if st.connected:
            last = time.strftime("%H:%M", time.localtime(st.last_sync)) if st.last_sync else "—"
            return f"Connected to {st.server} · checked {last}"
        return "Looking for the server…"

    def find_server(_icon=None, _item=None) -> None:
        found = Agent.find_servers()
        if not found:
            _message("Kneedeck Agent", "No Kneedeck server found on this network.\nUse \"Server address…\" to type it.")
            return
        i = 0 if len(found) == 1 else _choose("Choose the Kneedeck server",
                                              [f"{f['name']} · {f['url']} · v{f['version']}" for f in found])
        if i is not None:
            save_server(found[i]["url"])

    def ask_server(_icon=None, _item=None) -> None:
        url = _ask_string("Kneedeck Agent", "Kneedeck server address (e.g. http://192.168.1.20:7520):", agent.server or "http://")
        if url:
            save_server(url)

    def ask_pin(_icon=None, _item=None) -> None:
        pin = _ask_string("Kneedeck Agent", "PIN of the Kneedeck server (empty = none):", secret=True)
        if pin is None:
            return
        with contextlib.suppress(PermissionError):
            settings.set_secrets({PIN_ENV: pin or None})
        agent.pin = pin or None
        agent.sync_now()

    def ask_dll(_icon=None, _item=None) -> None:
        import tkinter
        from tkinter import filedialog
        root = tkinter.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        try:
            path = filedialog.askopenfilename(parent=root, title="SimConnect.dll of MSFS 2020 (e.g. in the Little Navmap folder)",
                                              filetypes=[("SimConnect", "SimConnect*.dll"), ("DLL", "*.dll")])
        finally:
            root.destroy()
        if path:
            cfg["simconnect_dll"] = path
            settings.save()

    def open_server(_icon=None, _item=None) -> None:
        if agent.server:
            webbrowser.open(agent.server)

    def quit_(icon, _item) -> None:
        agent.stop()
        live.stop()
        icon.stop()

    frozen = getattr(sys, "frozen", False)
    menu = pystray.Menu(
        pystray.MenuItem(status_text, None, enabled=False),
        pystray.MenuItem(lambda _i: live.text(), None, enabled=False),
        pystray.MenuItem(lambda _i: charts.text(), None, enabled=False),
        pystray.MenuItem("Sync now", lambda *_: agent.sync_now(), default=True),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Find server…", lambda *_: threading.Thread(target=find_server, daemon=True).start()),
        pystray.MenuItem("Server address…", lambda *_: threading.Thread(target=ask_server, daemon=True).start()),
        pystray.MenuItem("PIN…", lambda *_: threading.Thread(target=ask_pin, daemon=True).start()),
        pystray.MenuItem("SimConnect.dll…", lambda *_: threading.Thread(target=ask_dll, daemon=True).start()),
        pystray.MenuItem("Open Kneedeck", open_server),
        pystray.MenuItem("Start with Windows", lambda *_: set_autostart_named(RUN_NAME, not autostart_enabled_named(RUN_NAME)),
                         checked=lambda _i: autostart_enabled_named(RUN_NAME), visible=frozen and sys.platform == "win32"),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit", quit_),
    )
    from pathlib import Path
    icon_file = Path(__file__).resolve().parent.parent / "web" / "icon-192.png"
    icon = pystray.Icon("kneedeck-agent", Image.open(icon_file), f"Kneedeck Agent {__version__}", menu)

    def refresh():   # keep tooltip and menu status current
        last_report = None
        while True:
            time.sleep(3)
            icon.title = "Kneedeck Agent · " + status_text()
            with contextlib.suppress(Exception):
                icon.update_menu()
            rep = agent.status.last_report
            if rep and rep is not last_report:
                last_report = rep
                with contextlib.suppress(Exception):
                    icon.notify("\n".join(rep[:4]), "Kneedeck Agent")

    threading.Thread(target=refresh, daemon=True).start()
    icon.run()
    return 0
