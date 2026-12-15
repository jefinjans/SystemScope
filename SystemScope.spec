# Windows x64 folder bundle. Both executables share one runtime.
from PyInstaller.utils.hooks import copy_metadata
from pathlib import Path
import sys

base = Path(sys.base_prefix)
stable_abi = next(path for path in (base / "python3.dll", base / "DLLs/python3.dll") if path.is_file())

metadata = []
for package in ("PySide6-Essentials", "shiboken6", "pyqtgraph", "numpy", "psutil"):
    metadata.extend(copy_metadata(package))

gui = Analysis(["app/desktop.py"], pathex=[SPECPATH], datas=metadata,
               excludes=["pytest", "matplotlib", "scipy", "OpenGL", "tkinter", "IPython"])
cli = Analysis(["app/main.py"], pathex=[SPECPATH])

def executable(analysis, name, console):
    return EXE(PYZ(analysis.pure), analysis.scripts, [], exclude_binaries=True,
               name=name, console=console, upx=False)

COLLECT(executable(gui, "SystemScope", False), executable(cli, "SystemScope-CLI", True),
        gui.binaries, cli.binaries, gui.datas, cli.datas,
        [("python3.dll", str(stable_abi), "BINARY")], name="SystemScope", upx=False)
