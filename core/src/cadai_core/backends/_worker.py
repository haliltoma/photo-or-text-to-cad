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


def main() -> int:
    sys.path.insert(0, HERE)
    with open("job.json", encoding="utf-8") as f:
        job = json.load(f)
    task = job["task"]
    try:
        if task == "run_model":
            import _w_run as mod
        elif task in ("analyze", "measure", "features", "to_glb"):
            import _w_analyze as mod
        elif task == "clean_mesh":
            import _w_clean as mod
        elif task == "render":
            import _w_render as mod
        elif task == "image_preview":
            import _w_image as mod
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
