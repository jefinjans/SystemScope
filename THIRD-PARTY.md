# Third-party components

The project MIT license covers SystemScope source. The portable folder includes separate libraries with their own notices and license terms.

| Component | Source and license information |
|---|---|
| CPython | [CPython 3.10 source](https://github.com/python/cpython/tree/3.10). See `licenses/Python.txt`. |
| Qt, PySide6 and Shiboken | [Qt 6.8.3 sources](https://download.qt.io/archive/qt/6.8/6.8.3/submodules/) and [Qt for Python sources](https://code.qt.io/cgit/pyside/pyside-setup.git/tag/?h=v6.8.3). This build uses shared libraries. See `licenses/LGPL-3.0.txt`, `licenses/GPL-3.0.txt` and the wheel metadata under `_internal`. |
| PyQtGraph | [PyQtGraph](https://github.com/pyqtgraph/pyqtgraph). MIT and included color-map notices. |
| NumPy | [NumPy](https://github.com/numpy/numpy). Its wheel license includes bundled numerical-library notices. |
| psutil | [psutil](https://github.com/giampaolo/psutil). BSD license. |
| PyInstaller bootloader | [PyInstaller](https://github.com/pyinstaller/pyinstaller). See `licenses/PyInstaller.txt` for its license and bootloader exception. |

The binary package includes upstream wheel metadata under `_internal/*.dist-info`. Keep these files with the runtime when copying the portable folder.
