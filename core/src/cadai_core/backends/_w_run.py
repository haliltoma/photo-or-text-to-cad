"""Worker task ``run_model``: execute the untrusted model script, export STEP.

Runs inside the sandbox. Contract of the script is in ``build123d_backend``'s docstring.
Only the STEP file is written here; meshes and measurements come from a second, separate
worker that reads that STEP, so a script cannot influence them except through geometry.
"""

from __future__ import annotations

import ast
import math
import traceback

SCRIPT_NAME = "model.py"
MAX_ERROR_CHARS = 800


def _split_at_params(tree: ast.Module) -> tuple[ast.Module, ast.Module, bool]:
    """Split the module right after the top-level ``PARAMS = {...}`` assignment."""
    for i, node in enumerate(tree.body):
        if (
            isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "PARAMS" for t in node.targets)
        ) or (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == "PARAMS"
        ):
            head = ast.Module(body=tree.body[: i + 1], type_ignores=[])
            tail = ast.Module(body=tree.body[i + 1 :], type_ignores=[])
            return head, tail, True
    return ast.Module(body=[], type_ignores=[]), tree, False


def _error(exc: BaseException, source_lines: list[str]) -> dict:
    line = None
    if isinstance(exc, SyntaxError) and exc.filename == SCRIPT_NAME:
        line = exc.lineno
    else:
        for fr in traceback.extract_tb(exc.__traceback__):
            if fr.filename == SCRIPT_NAME:
                line = fr.lineno
    msg = f"{type(exc).__name__}: {exc}"
    if isinstance(exc, SyntaxError):
        msg = f"SyntaxError: {exc.msg}"
    if line and 1 <= line <= len(source_lines):
        msg += f"\n  line {line}: {source_lines[line - 1].strip()}"
    if len(msg) > MAX_ERROR_CHARS:
        msg = msg[: MAX_ERROR_CHARS - 3] + "..."
    return {"ok": False, "error": msg, "line": line}


_TIPS = {
    "self_intersection": (
        "a fillet or chamfer bigger than the neighbouring edge or wall, a sweep/loft with a "
        "twisted or self-crossing profile, or pattern copies that overlap without being unioned"
    ),
    "zero_thickness": (
        "two features that nearly coincide, a wall of zero thickness, or a boolean on faces "
        "that touch exactly: overlap them by 0.1 mm or keep them apart"
    ),
    "open_shell": "a gap or missing face: a failed fillet/shell, or a loft that was not closed",
    "bad_orientation": "overlapping solids put in one Compound, or an inside-out shell",
}
_GENERIC_TIP = "the boolean/fillet result is broken; simplify the step that built the bad area"


def diagnose_invalid(shape) -> str:
    """The one diagnosis of an invalid solid: the analysis worker names the defect and where it
    is (``_w_analyze.diagnose_invalid``); this adds a concrete tip for the script's author."""
    from _w_analyze import diagnose_invalid as analyse

    found = analyse(shape)
    tip = _TIPS.get(found.get("kind", ""), _GENERIC_TIP)
    return (
        f"`result` is not a valid B-rep solid: {found['text']}. Likely: {tip}. "
        "Tip: check `.is_valid` after each fillet/boolean to find the step that breaks it."
    )


def run(job: dict) -> dict:
    with open(job["source_path"], encoding="utf-8") as f:
        source = f.read()
    lines = source.splitlines()
    overrides: dict = job.get("params") or {}
    g: dict = {"__name__": "__model__", "__file__": SCRIPT_NAME}
    try:
        tree = ast.parse(source, SCRIPT_NAME)
        head, tail, found = _split_at_params(tree)
        exec(compile(head, SCRIPT_NAME, "exec"), g)  # noqa: S102 - sandboxed by design
        if found and isinstance(g.get("PARAMS"), dict):
            g["PARAMS"].update(overrides)
        exec(compile(tail, SCRIPT_NAME, "exec"), g)  # noqa: S102
    except SystemExit as exc:
        return {"ok": False, "error": f"script called exit({exc.code!r})", "line": None}
    except BaseException as exc:  # noqa: BLE001 - every script failure becomes a verdict
        return _error(exc, lines)

    if "result" not in g:
        return {"ok": False, "error": "script did not define `result`", "line": None}
    from build123d import Compound, Curve, Sketch, Solid, export_step

    result = g["result"]
    if hasattr(result, "part") and type(result).__name__ == "BuildPart":
        result = result.part
    # Part, Sketch and Curve are all Compounds; only Part and plain Compound/Solid pass
    if not isinstance(result, Compound | Solid) or isinstance(result, Sketch | Curve):
        return {
            "ok": False,
            "error": (
                f"`result` must be a build123d Part, Solid or Compound, got {type(result).__name__}"
            ),
            "line": None,
        }
    try:
        n_solids = len(result.solids())
        volume = result.volume
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "error": f"`result` is unusable: {exc}"[:MAX_ERROR_CHARS],
            "line": None,
        }
    if n_solids == 0 or not math.isfinite(volume) or volume < 1e-9:
        return {
            "ok": False,
            "error": "`result` is empty (no solid with positive volume)",
            "line": None,
        }
    if not result.is_valid:
        try:
            why = diagnose_invalid(result)
        except Exception:  # noqa: BLE001 - never let the diagnosis hide the verdict
            why = "`result` is not a valid B-rep solid"
        return {"ok": False, "error": why[:MAX_ERROR_CHARS], "line": None}
    from _w_analyze import ocp_call

    if not ocp_call(job["step_path"], lambda p: export_step(result, p)):
        return {"ok": False, "error": "STEP export failed", "line": None}
    return {"ok": True}
