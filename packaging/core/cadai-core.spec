# -*- mode: python ; coding: utf-8 -*-
# PyInstaller --onedir spec of the cadai core (daemon + MCP server in one binary). Build: build.sh
import os
from pathlib import Path

import cadai_core
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

HERE = Path(SPECPATH)
PKG = Path(cadai_core.__file__).parent
BACKENDS = PKG / "backends"

datas, binaries, hiddenimports = [], [], []
for pkg in ("lib3mf", "build123d"):  # lib3mf: native lib loaded by path; build123d: data files
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

# Authoring guides (read with importlib.resources by `project guide`).
datas += collect_data_files("cadai_core", includes=["guides/*.md"])
# The sandbox worker is started as a script (`<exe> -I .../_worker.py`) and imports `_w_*` by name
# from its own directory: ship the sources as real files next to where `backends/` lives.
datas += [(str(p), "cadai_core/backends") for p in sorted(BACKENDS.glob("_w*.py"))]
datas += [(str(HERE / "VERSION"), ".")]

# Modules nothing imports statically but that `python -m` / the workers load by name; the `_w_*`
# modules are listed so PyInstaller follows their (lazy) imports of OCP, trimesh, scipy, PIL ...
# The stations are imported with importlib by name (stations/__init__.py), so take every submodule.
hiddenimports += collect_submodules("cadai_core")
hiddenimports += [
    "_w_run",
    "_w_analyze",
    "_w_clean",
    "_w_render",
    "_w_image",
    "_w_prism",
]

# Pulled in indirectly, not used by the core: cut to save size (before/after in packaging/README.md).
excludes = [
    "jedi", "parso", "pytest", "tkinter", "setuptools",
    "pip", "wheel", "PyInstaller", "notebook", "zmq", "jupyter_client", "jupyter_core",
]

a = Analysis(
    [str(HERE / "entry.py")],
    pathex=[str(BACKENDS)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=excludes,
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="cadai-core",
    console=True,
    upx=False,
    # macOS: PyInstaller ad-hoc signs every Mach-O it writes; Windows/Linux ignore this.
    codesign_identity=None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="cadai-core")
