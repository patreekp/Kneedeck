"""Builds the Windows app: dist/Kneedeck/Kneedeck.exe (one folder, no console, tray icon).

    pip install -e .[build]
    python packaging/build_exe.py

The folder can be zipped and copied anywhere: no Python needed on the target PC.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENTRY = ROOT / "packaging" / "kneedeck_exe.py"


def main() -> int:
    ENTRY.write_text("import sys\nfrom kneedeck.__main__ import main\n\nsys.exit(main())\n", encoding="utf-8")
    args = [
        sys.executable, "-m", "PyInstaller", str(ENTRY),
        "--noconfirm", "--clean", "--onedir", "--windowed",
        "--name", "Kneedeck",
        "--icon", str(ROOT / "packaging" / "kneedeck.ico"),
        "--distpath", str(ROOT / "dist"), "--workpath", str(ROOT / "build" / "pyinstaller"),
        "--specpath", str(ROOT / "build"),
        "--collect-data", "kneedeck",          # web client, examples, data tables
        "--collect-submodules", "kneedeck",    # providers are imported by name
        "--collect-data", "pygeomag",          # WMM coefficient files
        "--collect-submodules", "uvicorn",
        "--hidden-import", "pystray._win32",
        "--collect-submodules", "tkinter",     # dialogs of the agent
    ]
    # conda Pythons keep OpenSSL in Library/bin: without this PyInstaller may pick another program's
    # libssl/libcrypto from the PATH and the .exe fails with "DLL load failed while importing _ssl"
    conda_bin = Path(sys.base_prefix) / "Library" / "bin"
    for dll in ("libssl-3-x64.dll", "libcrypto-3-x64.dll"):
        if (conda_bin / dll).is_file():
            args += ["--add-binary", f"{conda_bin / dll}{os.pathsep}."]
    rc = subprocess.call(args, cwd=ROOT)
    if rc == 0:
        for f in ("LICENSE", "README.md"):
            shutil.copy(ROOT / f, ROOT / "dist" / "Kneedeck" / f)
        # same program, started as the agent because of its name (for the sim PC when the server is elsewhere)
        shutil.copy(ROOT / "dist" / "Kneedeck" / "Kneedeck.exe", ROOT / "dist" / "Kneedeck" / "Kneedeck Agent.exe")
        print("built:", ROOT / "dist" / "Kneedeck" / "Kneedeck.exe")
    return rc


if __name__ == "__main__":
    sys.exit(main())
