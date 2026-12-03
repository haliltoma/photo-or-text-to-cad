"""Entry point of every sandboxed worker process: ``python -I _worker.py``.

Reads ``job.json`` from the current directory (the scratch dir), runs the named task and
writes ``result.json`` there. Stdlib only at import time; heavy modules load per task.
It lives in a file of its own (no package imports) so the sandbox only has to expose this
directory and a worker start costs no pydantic/starlette import.
"""

import json
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))


def _seccomp_if_asked() -> None:
    """A worker started through a custom command (packaged app) installs its own filter when
    the bubblewrap sandbox asked for it (a one-time token in the environment). The default
    command gets its filter from the shim, which has already consumed the token. If the filter
    cannot be installed and confirmed, the process ends before any model code: the parent then
    finds no marker and refuses the run."""
    if os.environ.get("CADAI_SECCOMP_TOKEN"):
        from cadai_core.backends.sandbox import install_seccomp_filter

        install_seccomp_filter()


def _load(name: str):
    """``_w_*`` as flat modules (``python -I _worker.py``) or from the package (packaged app)."""
    import importlib

    try:
        return importlib.import_module(name)
    except ImportError:
        return importlib.import_module(f"cadai_core.backends.{name}")


def main() -> int:
    sys.path.insert(0, HERE)
    _seccomp_if_asked()
    with open("job.json", encoding="utf-8") as f:
        job = json.load(f)
    task = job["task"]
    try:
        if task == "run_model":
            mod = _load("_w_run")
        elif task in ("analyze", "measure", "features", "to_glb"):
            mod = _load("_w_analyze")
        elif task == "clean_mesh":
            mod = _load("_w_clean")
        elif task == "render":
            mod = _load("_w_render")
        elif task == "image_preview":
            mod = _load("_w_image")
        else:
            raise ValueError(f"unknown task {task!r}")
        result = mod.run(job)
    except BaseException as exc:  # noqa: BLE001 - the parent must always get a verdict
        result = {
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}"[:600],
            "internal": True,
            "traceback": traceback.format_exc()[-2000:],
        }
    with open("result.json", "w", encoding="utf-8") as f:
        json.dump(result, f)
    return 0


if __name__ == "__main__":
    sys.exit(main())
