"""Build-time overlay on the INSTALLED copy of cadai_core in the packaging venv (never core/src).

Why: in a frozen build the Python children of the sandbox are this binary (`sys.executable`), which
lives OUTSIDE `sys.prefix` (`cadai-core/cadai-core` next to `_internal/`). The macOS seatbelt profile only
lets a worker read `sys.prefix` and the worker directory, so the bootloader cannot read its own PKG
archive ("PYI-...: Could not load PyInstaller's embedded PKG archive"). The fix belongs in
`core/src/cadai_core/backends/sandbox.py::_python_read_roots` (see packaging/README.md); until it is
there this script applies the same one-line change to the copy that gets frozen. It does nothing when
the installed copy already mentions `sys.executable` in `_python_read_roots`.

Usage: python apply_core_patches.py <python-of-the-venv>   (prints what it did)
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ANCHOR = "    roots = {Path(sys.prefix), Path(sys.base_prefix), Path(sys.exec_prefix)}\n"
PATCH = ANCHOR + (
    "    if getattr(sys, \"frozen\", False):  # frozen: the interpreter is the app binary\n"
    "        roots.add(Path(sys.executable).resolve().parent)\n"
)


def main() -> int:
    spec = importlib.util.find_spec("cadai_core.backends.sandbox")
    if spec is None or spec.origin is None:
        print("apply_core_patches: cadai_core is not installed", file=sys.stderr)
        return 1
    path = Path(spec.origin)
    text = path.read_text(encoding="utf-8")
    start = text.find("def _python_read_roots")
    body = text[start : text.find("\n\n\n", start)] if start >= 0 else ""
    if "sys.executable" in body:
        print("apply_core_patches: core already handles the frozen executable; nothing to do")
        return 0
    if ANCHOR not in text:
        print("apply_core_patches: anchor not found; core changed, review this script", file=sys.stderr)
        return 1
    path.write_text(text.replace(ANCHOR, PATCH, 1), encoding="utf-8")
    print(f"apply_core_patches: patched {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
