"""Single entry point of the frozen core (PyInstaller --onedir).

    cadai-core daemon [daemon flags]     == python -m cadai_core.daemon
    cadai-core mcp    [mcp flags]        == python -m cadai_core.mcp
    cadai-core --version

Inside a frozen build ``sys.executable`` is this binary, not a Python interpreter. The core starts
Python children with ``sys.executable`` (the sandbox launcher ``-I -S -c <code> ...``, the sandbox worker
``-I <path>/_worker.py`` and the MCP server's daemon ``-m cadai_core.daemon``). Any other argument
vector is therefore served by a minimal interpreter emulation (``-I -S -E -u``, ``-c``, ``-m``, a script
path), so the core needs no change to run frozen.
"""

from __future__ import annotations

import multiprocessing
import os
import runpy
import sys

VERSION_FILE = "VERSION"


def _version() -> str:
    from importlib import metadata

    try:
        return metadata.version("cadai-core")
    except metadata.PackageNotFoundError:
        base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
        try:
            with open(os.path.join(base, VERSION_FILE), encoding="utf-8") as f:
                return f.read().strip()
        except OSError:
            return "unknown"


def _finish(code: int) -> None:
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)


def _run_module(name: str, argv: list[str]) -> None:
    sys.argv = [name, *argv]
    runpy.run_module(name, run_name="__main__", alter_sys=True)


def _python_compat(args: list[str]) -> None:
    """Emulate the few ``python`` invocations the core makes. Never returns."""
    i = 0
    while i < len(args) and args[i] in ("-I", "-S", "-E", "-s", "-u", "-B"):
        i += 1
    if i >= len(args):
        sys.stderr.write("cadai-core: expected 'daemon', 'mcp' or --version\n")
        _finish(2)
    flag = args[i]
    if flag == "-c" and i + 1 < len(args):
        code = args[i + 1]
        sys.argv = ["-c", *args[i + 2 :]]
        exec(compile(code, "<string>", "exec"), {"__name__": "__main__", "__builtins__": __builtins__})
        _finish(0)
    if flag == "-m" and i + 1 < len(args):
        _run_module(args[i + 1], args[i + 2 :])
        _finish(0)
    if not flag.startswith("-") and os.path.isfile(flag):
        sys.argv = [flag, *args[i + 1 :]]
        try:
            runpy.run_path(flag, run_name="__main__")
        except SystemExit as exc:
            code = exc.code
            _finish(code if isinstance(code, int) else (0 if code is None else 1))
        _finish(0)
    sys.stderr.write(f"cadai-core: unsupported arguments: {args!r}\n")
    _finish(2)


def main() -> None:
    multiprocessing.freeze_support()
    args = sys.argv[1:]
    if args[:1] in (["--version"], ["-V"]):
        print(f"cadai-core {_version()}")
        _finish(0)
    if args[:1] == ["daemon"]:
        _run_module("cadai_core.daemon", args[1:])
    elif args[:1] == ["mcp"]:
        _run_module("cadai_core.mcp", args[1:])
    else:
        _python_compat(args)
    _finish(0)


if __name__ == "__main__":
    try:
        main()
    except SystemExit as exc:
        _finish(exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1))
