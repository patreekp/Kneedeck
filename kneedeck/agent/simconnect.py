"""MSFS 2020 SimConnect adapter for the agent (P4b), straight on SimConnect.dll through ctypes (no extra package).

SimConnect.dll is not shipped with Kneedeck: it is loaded from the sim PC (see `find_dll`). Little Navmap carries
one (`SimConnect_msfs_2020.dll`), and so does the MSFS SDK.
The user aircraft's state is requested once a second (SIMCONNECT_PERIOD_SECOND) and read with GetNextDispatch.
"""

from __future__ import annotations

import ctypes
import os
import struct
import subprocess
import sys
from pathlib import Path

# Simulation variables, all FLOAT64 except the title. Order = order in the data block.
VARS = [
    ("PLANE LATITUDE", "degrees", "lat"),
    ("PLANE LONGITUDE", "degrees", "lon"),
    ("PLANE ALTITUDE", "feet", "alt"),
    ("PLANE ALT ABOVE GROUND", "feet", "agl"),
    ("PLANE HEADING DEGREES TRUE", "degrees", "hdg"),
    ("GPS GROUND TRUE TRACK", "degrees", "trk"),
    ("GROUND VELOCITY", "knots", "gs"),
    ("AIRSPEED INDICATED", "knots", "ias"),
    ("VERTICAL SPEED", "feet per minute", "vs"),
    ("SIM ON GROUND", "bool", "on_ground"),
]
TITLE_LEN = 256
DT_FLOAT64, DT_STRING256 = 4, 9                         # SIMCONNECT_DATATYPE
PERIOD_SECOND = 4                                       # SIMCONNECT_PERIOD
RECV_EXCEPTION, RECV_OPEN, RECV_QUIT, RECV_SIMOBJECT_DATA = 1, 2, 3, 8
DATA_OFFSET = 40                                        # 10 DWORDs before dwData in SIMCONNECT_RECV_SIMOBJECT_DATA
UNUSED = 0xFFFFFFFF
DEFINE_ID, REQUEST_ID, USER_OBJECT = 1, 1, 0


class SimError(Exception):
    pass


# ---- where SimConnect.dll is -------------------------------------------------------------------------
def _lnm_dirs() -> list[Path]:
    """Little Navmap's install folder: the running program first, then the usual places."""
    out: list[Path] = []
    if sys.platform == "win32":
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-Command",
                                "(Get-Process littlenavmap -ErrorAction SilentlyContinue | Select-Object -First 1).Path"],
                               capture_output=True, text=True, timeout=10,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if r.stdout.strip():
                out.append(Path(r.stdout.strip()).parent)
        except (OSError, subprocess.SubprocessError):
            pass
    for base in (os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)"),
                 os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs"), "C:\\", "D:\\", "E:\\", "F:\\",
                 "D:\\Program Files", "E:\\Program Files"):
        if base:
            out.append(Path(base) / "Little Navmap")
    return out


def candidates(configured: str | None = None) -> list[Path]:
    c: list[Path] = []
    for v in (configured, os.environ.get("KNEEDECK_SIMCONNECT_DLL")):
        if v:
            c.append(Path(v))
    if getattr(sys, "frozen", False):
        c.append(Path(sys.executable).parent / "SimConnect.dll")
    for sdk in (os.environ.get("MSFS_SDK"), "C:\\MSFS SDK"):
        if sdk:
            c.append(Path(sdk) / "SimConnect SDK" / "lib" / "SimConnect.dll")
    for d in _lnm_dirs():
        c += [d / "SimConnect_msfs_2020.dll", d / "SimConnect.dll"]
    return c


def find_dll(configured: str | None = None) -> Path | None:
    return next((p for p in candidates(configured) if p.is_file()), None)


# ---- data block ----------------------------------------------------------------------------------------
def data_size() -> int:
    return 8 * len(VARS) + TITLE_LEN


def parse_data(block: bytes) -> dict:
    """The dwData block of our definition -> live state for the server."""
    vals = struct.unpack_from(f"<{len(VARS)}d", block, 0)
    st = {key: v for (_n, _u, key), v in zip(VARS, vals, strict=True)}
    st["on_ground"] = bool(round(st["on_ground"]))
    title = block[8 * len(VARS):8 * len(VARS) + TITLE_LEN].split(b"\0", 1)[0]
    st["aircraft"] = title.decode("utf-8", "replace")
    for k in ("alt", "agl", "gs", "ias", "vs"):
        st[k] = round(st[k])
    for k in ("hdg", "trk"):
        st[k] = round(st[k] % 360, 1)
    return st


def in_flight(st: dict) -> bool:
    """In the menus MSFS reports a position at 0,0: nothing to show."""
    return not (abs(st["lat"]) < 0.01 and abs(st["lon"]) < 0.01)


# ---- connection --------------------------------------------------------------------------------------
class SimConnect:
    def __init__(self, dll_path: Path):
        try:
            self.dll = ctypes.WinDLL(str(dll_path))
        except (OSError, AttributeError) as e:
            raise SimError(f"cannot load {dll_path}: {e}") from e
        d = self.dll
        H = ctypes.c_void_p
        d.SimConnect_Open.argtypes = [ctypes.POINTER(H), ctypes.c_char_p, ctypes.c_void_p, ctypes.c_uint32, H, ctypes.c_uint32]
        d.SimConnect_Close.argtypes = [H]
        d.SimConnect_AddToDataDefinition.argtypes = [H, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int,
                                                     ctypes.c_float, ctypes.c_uint32]
        d.SimConnect_RequestDataOnSimObject.argtypes = [H, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int,
                                                        ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32]
        d.SimConnect_GetNextDispatch.argtypes = [H, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_uint32)]
        for f in ("SimConnect_Open", "SimConnect_Close", "SimConnect_AddToDataDefinition",
                  "SimConnect_RequestDataOnSimObject", "SimConnect_GetNextDispatch"):
            getattr(d, f).restype = ctypes.c_long        # HRESULT
        self.h = ctypes.c_void_p()
        self.open = False

    def connect(self, name: str = "Kneedeck Agent") -> bool:
        """False while MSFS is not running."""
        if self.dll.SimConnect_Open(ctypes.byref(self.h), name.encode(), None, 0, None, 0) != 0:
            self.h = ctypes.c_void_p()
            return False
        for datum, unit, _k in VARS:
            self._ok(self.dll.SimConnect_AddToDataDefinition(self.h, DEFINE_ID, datum.encode(), unit.encode(),
                                                             DT_FLOAT64, 0.0, UNUSED), datum)
        self._ok(self.dll.SimConnect_AddToDataDefinition(self.h, DEFINE_ID, b"TITLE", None, DT_STRING256, 0.0, UNUSED), "TITLE")
        self._ok(self.dll.SimConnect_RequestDataOnSimObject(self.h, REQUEST_ID, DEFINE_ID, USER_OBJECT, PERIOD_SECOND,
                                                            0, 0, 0, 0), "request")
        self.open = True
        return True

    def _ok(self, hr: int, what: str) -> None:
        if hr != 0:
            self.close()
            raise SimError(f"SimConnect refused {what} (0x{hr & 0xFFFFFFFF:08X})")

    def poll(self) -> dict | None:
        """The newest aircraft state waiting in the queue, or None. SimError when the sim quits."""
        latest = None
        p, n = ctypes.c_void_p(), ctypes.c_uint32()
        while self.open and self.dll.SimConnect_GetNextDispatch(self.h, ctypes.byref(p), ctypes.byref(n)) == 0:
            size, _ver, rid = struct.unpack_from("<3I", ctypes.string_at(p.value, 12))
            if rid == RECV_QUIT:
                self.close()
                raise SimError("the simulator was closed")
            if rid == RECV_SIMOBJECT_DATA and size >= DATA_OFFSET + data_size():
                latest = parse_data(ctypes.string_at(p.value + DATA_OFFSET, data_size()))
        return latest

    def close(self) -> None:
        if self.h:
            self.dll.SimConnect_Close(self.h)
        self.h = ctypes.c_void_p()
        self.open = False
