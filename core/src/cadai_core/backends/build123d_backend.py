"""build123d geometry backend: sandboxed model execution, export, measurement, rendering.

Model source contract (this is the rule given to the AI):

1. The script is plain Python using ``build123d``. Units are millimetres, Z is up.
2. Parameters live in ONE literal dict at the top level, with their defaults::

       PARAMS = {"width": 40.0, "hole_d": 5.0}

   ``build(source, out_dir, params={"width": 50})`` overrides them (overrides are applied
   right after that statement runs, so later code sees the new values). A name that is
   not a key of ``PARAMS`` is an error, as is passing params to a script without ``PARAMS``.
3. The script must leave a build123d ``Part``, ``Solid`` or ``Compound`` with positive volume
   in a variable named ``result`` (a ``BuildPart`` is unwrapped to its ``.part``).
4. The script writes no files and does not export. The backend exports STEP, STL and GLB.

Trust boundary (the parent never trusts anything the sandbox can write):

* The model source lives in a private directory the sandbox can only READ. ``out_dir`` and
  the scratch dirs are the only writable places; the parent checks them with ``O_NOFOLLOW``
  / ``fstat`` (``_safe_fs``) and accepts only regular files with the expected names
  (``model.step``/``model.stl``/``model.glb``) and a bounded size. The source copy
  ``out_dir/model.py`` is written by the parent AFTER the sandbox has ended.
* ``out_dir`` must be empty, or hold only regular leftovers of a previous build (those are
  deleted). Anything else (a link, FIFO, directory, foreign file) makes ``build`` fail with
  ``ok=False`` without touching it. A build whose worker leaves foreign entries behind fails
  and ``out_dir`` is emptied again, so the next build with the same directory works.
* The parent only ever parses JSON, size-capped and schema-validated (``_validate_result``).
  STEP/STL/GLB/PNG bytes are produced and parsed inside the sandbox; the parent copies a
  PNG/GLB only after a size and magic-number check and never imports build123d, trimesh
  or Pillow.
* A strong (kernel) sandbox is required unless ``allow_weak_sandbox=True`` is passed.

Architecture: ``build`` runs two sandboxed worker processes. The first executes the script
and writes only ``model.step``; the second reads that STEP, tessellates it, tests the real
STL for watertightness and measures. So the numbers come from code the script cannot touch.
The parent process never imports build123d (importing it holds the GIL for ~1.5 s).

Render library choice: own numpy z-buffer rasteriser + Pillow. pyrender/pyvista/vtk need
OpenGL/OSMesa/EGL (GPU or a system software GL, different per OS, 100+ MB for vtk);
matplotlib's painter's algorithm mis-orders overlapping faces. numpy and Pillow are already
needed (trimesh) or ~4 MB, wheels exist for macOS/Linux/Windows, and nothing talks to a
display, so headless behaviour is identical on all three.
"""

from __future__ import annotations

import ast
import json
import math
import os
import stat
import tempfile
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from cadai_core.backends import _safe_fs as safe_fs
from cadai_core.backends.api import (
    BuildResult,
    Feature,
    GeometryBackend,
    Measurements,
    RenderRequest,
)
from cadai_core.backends.sandbox import (
    Sandbox,
    SandboxLimits,
    SandboxMode,
    SandboxResult,
    SandboxUnavailable,
    default_sandbox,
    get_sandbox_policy,
    sandbox_status,
)
from cadai_core.backends.worker_cmd import is_default, worker_command

WORKER = Path(__file__).resolve().parent / "_worker.py"
_worker_argv = worker_command  # the ``worker_command`` constructor argument shadows the name
MODEL_FILE = "model.py"
STEP_FILE = "model.step"
STL_FILE = "model.stl"
GLB_FILE = "model.glb"
#: Names the sandbox may leave in ``out_dir``; every other entry fails the build.
WORKER_OUTPUTS = frozenset({STEP_FILE, STL_FILE, GLB_FILE})
#: Names a previous build may have left behind (removed when ``out_dir`` is reused).
MESH_REPORT_FILE = "mesh_report.json"
OWN_FILES = WORKER_OUTPUTS | {MODEL_FILE, MESH_REPORT_FILE}
MAX_STDOUT_TAIL = 4000
MAX_ERROR_CHARS = 800
#: Largest file the parent accepts from / hands to a worker.
MAX_ARTIFACT_BYTES = 512 * 2**20
MAX_PNG_BYTES = 64 * 2**20
MAX_RESULT_BYTES = 1 * 2**20
MAX_FEATURES = 5000
MODEL_SUFFIXES = frozenset({".step", ".stp", ".stl", ".3mf", ".glb", ".obj", ".ply"})
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
GLB_MAGIC = b"glTF"
JPEG_MAGIC = b"\xff\xd8\xff"


class BackendError(RuntimeError):
    """A method other than ``build`` could not do its job (bad file, worker crash)."""


class _BadResult(ValueError):
    """The worker's ``result.json`` violates the schema."""


def _trim(text: str, limit: int = MAX_ERROR_CHARS) -> str:
    text = text.strip()
    return text if len(text) <= limit else "..." + text[-(limit - 3) :]


# --------------------------------------------------------------------------- result schema


def _reject_constant(name: str) -> None:
    raise _BadResult(f"non-finite number {name} in worker result")


def _num(v: Any, what: str) -> float:
    if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v):
        raise _BadResult(f"{what} must be a finite number")
    return float(v)


def _vec3(v: Any, what: str) -> tuple[float, float, float]:
    if not isinstance(v, list) or len(v) != 3:
        raise _BadResult(f"{what} must be a list of 3 numbers")
    return (_num(v[0], what), _num(v[1], what), _num(v[2], what))


def _exact_keys(d: Any, keys: set[str], what: str) -> dict[str, Any]:
    if not isinstance(d, dict) or set(d) != keys:
        raise _BadResult(f"{what} must have exactly the fields {sorted(keys)}")
    return d


def _measurements(d: Any) -> dict[str, Any]:
    d = _exact_keys(
        d,
        {
            "volume_mm3",
            "area_mm2",
            "bbox_min",
            "bbox_max",
            "solids",
            "mesh_watertight",
            "center_of_mass",
        },
        "measurements",
    )
    solids = d["solids"]
    if isinstance(solids, bool) or not isinstance(solids, int) or not 0 <= solids <= 10**9:
        raise _BadResult("solids must be a non-negative integer")
    if d["mesh_watertight"] is not None and not isinstance(d["mesh_watertight"], bool):
        raise _BadResult("mesh_watertight must be a boolean or null")
    com = d["center_of_mass"]
    return {
        "volume_mm3": _num(d["volume_mm3"], "volume_mm3"),
        "area_mm2": _num(d["area_mm2"], "area_mm2"),
        "bbox_min": _vec3(d["bbox_min"], "bbox_min"),
        "bbox_max": _vec3(d["bbox_max"], "bbox_max"),
        "solids": solids,
        "mesh_watertight": d["mesh_watertight"],
        "center_of_mass": None if com is None else _vec3(com, "center_of_mass"),
    }


def _job_view(v: Mapping[str, Any]) -> dict[str, Any]:
    """One custom view as the worker reads it (numbers only, label capped)."""
    try:
        section = v.get("section")
        focus = v.get("focus")
        return {
            "label": str(v["label"])[:40],
            "toward": [float(x) for x in v["toward"]],
            "up": [float(x) for x in v["up"]] if v.get("up") else None,
            "section": [list(map(float, section[0])), list(map(float, section[1]))]
            if section
            else None,
            "focus": [list(map(float, focus[0])), float(focus[1])] if focus else None,
        }
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        raise BackendError(f"a custom view is malformed: {exc}") from exc


_FEATURE_BASE = {"kind", "origin", "axis", "radius_mm", "depth_mm"}
_FEATURE_VEC3 = {"origin", "axis", "entry", "inward", "direction"}
_FEATURE_STR = {"kind", "mouth", "entry_note", "shape"}
_FEATURE_BOOL = {"through"}


def _feature(d: Any) -> dict[str, Any]:
    """One feature: the base fields are required; the optional ones are the rest of
    ``api.Feature`` (so a worker that knows more still validates), each with its own type."""
    from cadai_core.backends.api import Feature

    if not isinstance(d, dict) or not _FEATURE_BASE <= set(d) <= set(Feature.model_fields):
        raise _BadResult(
            f"feature must have the fields {sorted(_FEATURE_BASE)} and optionally others of "
            "the Feature model"
        )
    out: dict[str, Any] = {}
    for key, value in d.items():
        if key in _FEATURE_STR:
            if key == "kind" and (not isinstance(value, str) or not 0 < len(value) <= 64):
                raise _BadResult("feature kind must be a short string")
            if value is not None and not isinstance(value, str):
                raise _BadResult(f"{key} must be a string")
            out[key] = value
        elif key in _FEATURE_BOOL:
            if value is not None and not isinstance(value, bool):
                raise _BadResult(f"{key} must be a boolean or null")
            out[key] = value
        elif key in _FEATURE_VEC3:
            out[key] = None if value is None and key != "origin" else _vec3(value, key)
        else:
            out[key] = None if value is None else _num(value, key)
    return out


_MESH_INTS = (
    "triangles_in",
    "triangles_out",
    "degenerate_dropped",
    "vertices_merged",
    "vertices_unused_dropped",
    "bodies",
    "expected_bodies",
)
_MESH_BOOLS = ("watertight", "winding_consistent", "strict")


def _mesh_report(d: Any) -> dict[str, Any]:
    d = _exact_keys(d, {*_MESH_INTS, *_MESH_BOOLS, "volume_mm3"}, "mesh report")
    out: dict[str, Any] = {}
    for key in _MESH_INTS:
        v = d[key]
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 10**10:
            raise _BadResult(f"{key} must be a non-negative integer")
        out[key] = v
    for key in _MESH_BOOLS:
        if not isinstance(d[key], bool):
            raise _BadResult(f"{key} must be a boolean")
        out[key] = d[key]
    out["volume_mm3"] = _num(d["volume_mm3"], "volume_mm3")
    return out


MAX_VIEWS = 16
MAX_PROBES = 256
MAX_PROBE_POINTS = 64


def _render_extras(data: dict[str, Any], out: dict[str, Any]) -> None:
    """The probe answers of a render: ``visible[view][probe] = [seen, total]``, ``ppm[view]``."""
    visible = data.get("visible")
    if visible is not None:
        if not isinstance(visible, dict) or len(visible) > MAX_VIEWS:
            raise _BadResult("visible must be an object with at most one entry per view")
        checked: dict[str, dict[str, list[int]]] = {}
        for label, per in visible.items():
            if not isinstance(per, dict) or len(per) > MAX_PROBES:
                raise _BadResult("visible entries must be objects of probe results")
            row: dict[str, list[int]] = {}
            for pid, pair in per.items():
                ok = (
                    isinstance(pair, list)
                    and len(pair) == 2
                    and all(isinstance(x, int) and not isinstance(x, bool) and x >= 0 for x in pair)
                )
                if not ok or pair[0] > pair[1]:
                    raise _BadResult("a probe result must be [seen, total]")
                row[str(pid)] = pair
            checked[str(label)] = row
        out["visible"] = checked
    ppm = data.get("ppm")
    if ppm is not None:
        if not isinstance(ppm, dict) or len(ppm) > MAX_VIEWS:
            raise _BadResult("ppm must be an object with one number per view")
        out["ppm"] = {str(k): _num(v, "ppm") for k, v in ppm.items()}
    failed = data.get("failed")
    if failed is not None:
        if not isinstance(failed, dict) or not all(isinstance(v, str) for v in failed.values()):
            raise _BadResult("failed must map view names to messages")
        out["failed"] = {str(k): _trim(v, 200) for k, v in failed.items()}


def _validate_result(data: Any, task: str) -> dict[str, Any]:
    """Strictly validate and normalise what a worker wrote; raises :class:`_BadResult`.

    Unknown fields, wrong types, NaN/Infinity and oversized lists are errors, so the
    parent only ever sees plain, bounded, finite values.
    """
    if not isinstance(data, dict) or not isinstance(data.get("ok"), bool):
        raise _BadResult("result must be an object with a boolean `ok`")
    if not data["ok"]:
        extra = set(data) - {"ok", "error", "line", "internal", "traceback"}
        if extra:
            raise _BadResult(f"unexpected field(s) {sorted(extra)}")
        error, line = data.get("error", "worker failed"), data.get("line")
        if not isinstance(error, str):
            raise _BadResult("error must be a string")
        if line is not None and (isinstance(line, bool) or not isinstance(line, int)):
            raise _BadResult("line must be an integer or null")
        return {"ok": False, "error": _trim(error), "line": line}
    allowed = {"ok"}
    out: dict[str, Any] = {"ok": True}
    if task in ("analyze", "measure"):
        allowed.add("measurements")
        out["measurements"] = _measurements(data.get("measurements"))
    if task in ("analyze", "features"):
        allowed.add("features")
        if task == "features" and "measurements" in data:  # mesh inputs report both
            allowed.add("measurements")
            _measurements(data["measurements"])
        feats = data.get("features")
        if not isinstance(feats, list) or len(feats) > MAX_FEATURES:
            raise _BadResult(f"features must be a list of at most {MAX_FEATURES}")
        out["features"] = [_feature(f) for f in feats]
    if task == "clean_mesh":
        allowed.add("mesh")
        out["mesh"] = _mesh_report(data.get("mesh"))
    if task == "render":
        allowed.update({"size", "visible", "ppm", "failed"})
        _render_extras(data, out)
    if task == "image_preview":
        out.update(_image_result(data))
        allowed.update({"size", "orig", "format", "frames", "mime", "bytes"})
    if set(data) - allowed:
        raise _BadResult(f"unexpected field(s) {sorted(set(data) - allowed)}")
    return out


def _image_result(data: dict[str, Any]) -> dict[str, Any]:
    def pair(key: str) -> list[int]:
        v = data.get(key)
        ok = (
            isinstance(v, list)
            and len(v) == 2
            and all(isinstance(x, int) and not isinstance(x, bool) and 0 < x < 1 << 20 for x in v)
        )
        if not ok:
            raise _BadResult(f"{key} must be two positive integers")
        return list(v)

    mime = data.get("mime")
    fmt = data.get("format")
    frames = data.get("frames")
    if mime not in ("image/png", "image/jpeg") or not isinstance(fmt, str) or len(fmt) > 12:
        raise _BadResult("mime or format is invalid")
    if isinstance(frames, bool) or not isinstance(frames, int) or not 0 < frames < 1 << 20:
        raise _BadResult("frames must be a positive integer")
    return {
        "size": pair("size"),
        "orig": pair("orig"),
        "format": fmt,
        "frames": frames,
        "mime": mime,
    }


def _invalid(why: str) -> dict[str, Any]:
    return {
        "ok": False,
        "error": f"worker returned an invalid result: {_trim(why, 300)}",
        "line": None,
    }


def load_worker_result(path: Path, task: str) -> dict[str, Any] | None:
    """Read and validate ``result.json``. None if the worker wrote none; a malformed one
    becomes an ``ok=False`` verdict, never an exception."""
    if not os.path.lexists(path):
        return None
    try:
        raw = safe_fs.read_regular_bytes(path, MAX_RESULT_BYTES)
    except safe_fs.UnsafeFile as exc:
        return _invalid(f"result file rejected: {exc}")
    try:
        return _validate_result(json.loads(raw, parse_constant=_reject_constant), task)
    except RecursionError:
        return _invalid("result nests too deeply")
    except (ValueError, TypeError) as exc:  # JSON syntax, bad encoding, schema
        return _invalid(str(exc))


def check_params(source: str, params: Mapping[str, float] | None) -> str | None:
    """Return an error message if ``params`` do not fit the script's ``PARAMS``, else None."""
    if not params:
        return None
    for name, value in params.items():
        if (
            isinstance(value, bool)
            or not isinstance(value, int | float)
            or not math.isfinite(value)
        ):
            return f"parameter {name!r} must be a finite number, got {value!r}"
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None  # the worker reports the syntax error with its line number
    declared: dict[Any, Any] | None = None
    for node in tree.body:
        targets = node.targets if isinstance(node, ast.Assign) else [getattr(node, "target", None)]
        if any(isinstance(t, ast.Name) and t.id == "PARAMS" for t in targets):
            try:
                value = ast.literal_eval(node.value) if node.value is not None else None
            except ValueError:
                return "PARAMS must be a literal dict (names and numbers only)"
            declared = value if isinstance(value, dict) else None
            break
    if declared is None:
        return "params given but the script has no top-level literal `PARAMS = {...}`"
    unknown = sorted(set(params) - set(declared))
    if unknown:
        return f"unknown parameter(s) {unknown}; declared: {sorted(declared)}"
    return None


class Build123dBackend(GeometryBackend):
    name = "build123d"
    capabilities = {  # noqa: RUF012 - the contract declares an instance-style mapping
        "step": True,
        "stl": True,
        "glb": True,
        "fillet": True,
        "shell": True,
        "features": True,
        "section_render": True,
    }

    def __init__(
        self,
        *,
        sandbox: Sandbox | None = None,
        require_strong_sandbox: bool = True,
        allow_weak_sandbox: bool = False,
        sandbox_policy: str | None = None,
        worker_command: Sequence[str] | None = None,
        mesh_tolerance_mm: float = 0.01,
        mesh_angular_tolerance_rad: float = 0.1,
        memory_mb: int = 2048,
        max_disk_mb: int = 1024,
        max_files: int = 2000,
    ) -> None:
        """Without ``allow_weak_sandbox=True`` a kernel sandbox is REQUIRED.

        If none is available (Linux, Windows, macOS without ``sandbox-exec``), or a weak
        ``sandbox`` is passed, the backend is still created but ``build`` returns
        ``ok=False`` with an explanation and the other methods raise :class:`BackendError`;
        nothing is executed. ``allow_weak_sandbox=True`` runs model code with child-process
        limits only (no file, network or process isolation); every result then starts with
        ``[sandbox=weak]``.

        ``max_disk_mb`` / ``max_files`` bound everything a worker writes (output dir plus
        scratch); exceeding either kills the worker and fails the call.

        ``require_strong_sandbox`` is kept for old callers: ``True`` (the default) is the
        same as not allowing weak mode; ``False`` alone is an error, because weak mode must
        be requested by name with ``allow_weak_sandbox=True``.
        """
        if not require_strong_sandbox and not allow_weak_sandbox:
            raise ValueError(
                "require_strong_sandbox=False no longer enables weak mode; "
                "pass allow_weak_sandbox=True to run model code without kernel isolation"
            )
        if sandbox_policy not in (None, "strong_only", "allow_limited"):
            raise ValueError("sandbox_policy must be 'strong_only' or 'allow_limited'")
        self.allow_weak_sandbox = allow_weak_sandbox
        #: argv that runs one worker job (None: CADAI_WORKER_COMMAND, else this interpreter)
        self._worker_command = list(worker_command) if worker_command is not None else None
        #: None: follow the user's process-wide choice (daemon settings) at every call.
        self._policy_arg = sandbox_policy
        self._sandbox_arg = sandbox
        self._sandbox_set = False  # assigned by hand (tests, embedders): then it stays
        self._sandbox_value: Sandbox | None = None
        self._unavailable_set: str | None = None
        self.mesh_tolerance_mm = mesh_tolerance_mm
        self.mesh_angular_tolerance_rad = mesh_angular_tolerance_rad
        self.memory_mb = memory_mb
        self.max_disk_mb = max_disk_mb
        self.max_files = max_files

    # ------------------------------------------------------------------ sandbox choice

    @property
    def effective_policy(self) -> str:
        """``allow_limited`` when this backend or the user's setting allows limited mode."""
        if self.allow_weak_sandbox:
            return "allow_limited"
        return self._policy_arg or get_sandbox_policy()

    @property
    def limited_acknowledged(self) -> bool:
        """True when limited mode was chosen on purpose through the policy (not the legacy
        ``allow_weak_sandbox`` flag): the build station then accepts it with a warning."""
        return (self._policy_arg or get_sandbox_policy()) == "allow_limited"

    def _resolve(self) -> tuple[Sandbox | None, str | None]:
        if self._sandbox_set:
            return self._sandbox_value, self._unavailable_set
        policy = self.effective_policy
        reason: str | None = None
        sb = self._sandbox_arg
        if sb is None:
            try:
                sb = default_sandbox(require_strong=policy != "allow_limited")
            except SandboxUnavailable as exc:
                reason = str(exc)
        if sb is not None and sb.mode is SandboxMode.WEAK and policy != "allow_limited":
            reason = "only a WEAK sandbox was supplied"
            sb = None
        if sb is None:
            hint = sandbox_status().hint_tr
            reason = (
                f"no kernel sandbox available ({reason}); model code was NOT run. "
                "Pass allow_weak_sandbox=True (child-process limits only), or the user can allow "
                "limited mode in the app (sandbox_policy=allow_limited)."
                + (f" {hint}" if hint else "")
            )
        return sb, reason

    @property
    def sandbox(self) -> Sandbox | None:
        return self._resolve()[0]

    @sandbox.setter
    def sandbox(self, value: Sandbox | None) -> None:
        self._sandbox_set, self._sandbox_value = True, value

    @property
    def unavailable_reason(self) -> str | None:
        return self._resolve()[1]

    @unavailable_reason.setter
    def unavailable_reason(self, value: str | None) -> None:
        self._unavailable_set = value

    # ------------------------------------------------------------------ plumbing

    def _require_sandbox(self) -> Sandbox:
        if self.sandbox is None:
            raise BackendError(self.unavailable_reason or "no sandbox")
        return self.sandbox

    def _worker(
        self,
        job: dict[str, Any],
        scratch: Path,
        *,
        write_dirs: tuple[Path, ...] = (),
        read_dirs: tuple[Path, ...] = (),
        timeout_s: float,
    ) -> tuple[dict[str, Any] | None, SandboxResult]:
        sandbox = self._require_sandbox()
        safe_fs.write_new_file(scratch / "job.json", json.dumps(job).encode("utf-8"))
        argv = _worker_argv(self._worker_command)
        run = sandbox.run(
            argv,
            cwd=scratch,
            write_dirs=write_dirs,
            read_dirs=read_dirs if is_default(argv) else (*read_dirs, Path(argv[0]).resolve().parent),
            limits=SandboxLimits(
                timeout_s=timeout_s,
                memory_mb=self.memory_mb,
                max_total_mb=self.max_disk_mb,
                max_files=self.max_files,
            ),
        )
        if run.stderr.startswith("sandbox-exec:") and run.returncode not in (0, None):
            raise RuntimeError(f"sandbox could not start: {_trim(run.stderr)}")
        data = None
        if run.killed_for is None:
            data = load_worker_result(scratch / "result.json", job["task"])
        return data, run

    def _failure(self, run: SandboxResult, timeout_s: float) -> str:
        if run.killed_for == "timeout":
            return f"build timed out after {timeout_s:g}s and was killed"
        if run.killed_for == "memory":
            return f"build exceeded the memory limit (peak {run.peak_rss_mb:.0f} MB) and was killed"
        if run.killed_for == "seccomp":
            return (
                "the sandbox could not confirm its seccomp filter was active, so the run was "
                "refused and its result discarded"
            )
        if run.killed_for == "processes":
            return "script tried to start child processes and was killed"
        if run.killed_for == "disk":
            return (
                f"build exceeded the disk quota ({self.max_disk_mb} MB / {self.max_files} files "
                "in output + scratch) and was killed"
            )
        tail = _trim(run.stderr) or _trim(run.stdout) or "no output"
        return f"worker exited with code {run.returncode} without a result: {tail}"

    def _simple_job(self, task: str, model: Path, scratch: Path, **extra: Any) -> dict[str, Any]:
        model = Path(model)
        suffix = model.suffix.lower()
        if suffix not in MODEL_SUFFIXES:
            raise BackendError(f"unsupported model file type {model.suffix!r}")
        local = scratch / f"input{suffix}"
        try:
            # the caller's file may sit in a directory a worker once wrote to: no links,
            # FIFOs or devices, bounded size, never opened blocking
            safe_fs.copy_regular_file(model, local, MAX_ARTIFACT_BYTES, single_link=False)
        except FileNotFoundError as exc:
            raise BackendError(f"model file not found: {model}") from exc
        except safe_fs.UnsafeFile as exc:
            raise BackendError(f"model file rejected: {exc}") from exc
        return {
            "task": task,
            "model_path": str(local),
            "tolerance": self.mesh_tolerance_mm,
            "angular_tolerance": self.mesh_angular_tolerance_rad,
            **extra,
        }

    def _run_simple(self, job: dict[str, Any], scratch: Path, timeout_s: float = 120.0):
        data, run = self._worker(job, scratch, timeout_s=timeout_s)
        if data is None:
            raise BackendError(self._failure(run, timeout_s))
        if not data.get("ok"):
            raise BackendError(_trim(data.get("error", "unknown worker error")))
        return data

    # ------------------------------------------------------------------ build

    def build(
        self,
        source: str,
        out_dir: Path,
        params: Mapping[str, float] | None = None,
        timeout_s: float = 120.0,
    ) -> BuildResult:
        """Run ``source`` and export STEP/STL/GLB into ``out_dir``.

        ``out_dir`` is created if missing. It must be empty or hold only the regular
        files ``model.py/.step/.stl/.glb`` of a previous build (they are deleted first);
        otherwise the call fails with ``ok=False`` and leaves the directory untouched.
        The parent writes ``out_dir/model.py`` (a copy of ``source``) after the worker ended.
        """
        t0 = time.monotonic()
        out_dir = Path(os.path.abspath(out_dir))
        mode = self.sandbox.mode.value if self.sandbox else "none"
        header = f"[sandbox={mode}]"
        files: dict[str, str] = {}
        state = {"prepared": False, "purge": False}

        def fail(msg: str, line: int | None = None, out: str = "") -> BuildResult:
            if state["prepared"]:
                if state["purge"]:  # the worker may have littered out_dir
                    safe_fs.purge_dir(out_dir)
                self._write_source(out_dir, source, files)
            tail = (header + "\n" + out)[-MAX_STDOUT_TAIL:]
            return BuildResult(
                ok=False,
                error=_trim(msg),
                error_line=line,
                files=files,
                stdout_tail=tail,
                duration_s=time.monotonic() - t0,
            )

        if self.sandbox is None:
            return fail(self.unavailable_reason or "no sandbox available")
        try:
            safe_fs.prepare_out_dir(out_dir, OWN_FILES)
        except OSError as exc:
            return fail(f"output directory rejected: {exc}")
        state["prepared"] = True
        if (msg := check_params(source, params)) is not None:
            return fail(msg)

        step = out_dir / STEP_FILE
        with tempfile.TemporaryDirectory(prefix="cadai-run-") as tmp:
            root = Path(tmp)
            src_dir, run_dir, analyze_dir, clean_dir = (
                root / n for n in ("src", "run", "analyze", "clean")
            )
            for d in (src_dir, run_dir, analyze_dir, clean_dir):
                d.mkdir(mode=0o700)
            # the source sits where the sandbox can read but not write
            safe_fs.write_new_file(src_dir / MODEL_FILE, source.encode("utf-8"))
            job = {
                "task": "run_model",
                "source_path": str(src_dir / MODEL_FILE),
                "step_path": str(step),
                "params": dict(params or {}),
            }
            data, run = self._worker(
                job, run_dir, write_dirs=(out_dir,), read_dirs=(src_dir,), timeout_s=timeout_s
            )
            script_out = run.stdout[-MAX_STDOUT_TAIL:]
            state["purge"] = True  # from here on a failure empties out_dir
            if data is None:
                return fail(self._failure(run, timeout_s), out=script_out + run.stderr[-1000:])
            if not data["ok"]:
                return fail(data.get("error", "script failed"), data.get("line"), script_out)
            try:
                found = safe_fs.audit_dir(out_dir, {STEP_FILE}, MAX_ARTIFACT_BYTES)
            except OSError as exc:
                return fail(f"script left unacceptable output: {exc}", out=script_out)
            if STEP_FILE not in found:
                return fail("script finished but no STEP file was produced", out=script_out)

            # second worker: reads only the STEP, so the script cannot influence the numbers
            stl, glb = out_dir / STL_FILE, out_dir / GLB_FILE
            remaining = max(30.0, timeout_s - (time.monotonic() - t0))
            job2 = {
                "task": "analyze",
                "model_path": str(step),
                "stl_path": str(stl),
                "glb_path": str(glb),
                "tolerance": self.mesh_tolerance_mm,
                "angular_tolerance": self.mesh_angular_tolerance_rad,
            }
            data2, run2 = self._worker(
                job2, analyze_dir, write_dirs=(out_dir,), timeout_s=remaining
            )
            if data2 is None or not data2["ok"]:
                msg = self._failure(run2, remaining) if data2 is None else data2.get("error", "")
                return fail(f"analysis failed: {msg}", out=script_out)
            # third worker: the mesh that ships is cleaned and tested strictly (see _w_clean)
            job3 = {
                "task": "clean_mesh",
                "stl_path": str(stl),
                "glb_path": str(glb),
                "expected_bodies": data2["measurements"]["solids"],
            }
            data3, run3 = self._worker(
                job3, clean_dir, write_dirs=(out_dir,), timeout_s=max(30.0, remaining)
            )
            if data3 is None or not data3["ok"]:
                msg = self._failure(run3, remaining) if data3 is None else data3.get("error", "")
                return fail(f"mesh cleanup failed: {msg}", out=script_out)
            try:
                found = safe_fs.audit_dir(out_dir, WORKER_OUTPUTS, MAX_ARTIFACT_BYTES)
            except OSError as exc:
                return fail(f"analysis left unacceptable output: {exc}", out=script_out)
        files["step"] = str(step)
        for key, name, p in (("stl", STL_FILE, stl), ("glb", GLB_FILE, glb)):
            if name in found:
                files[key] = str(p)
        mesh_report = data3["mesh"]
        # the file that ships is the file that was tested: its strict result is the truth
        measurements = Measurements(
            **{**data2["measurements"], "mesh_watertight": mesh_report["strict"]}
        )
        self._write_mesh_report(out_dir, mesh_report, files)
        self._write_source(out_dir, source, files)
        return BuildResult(
            ok=True,
            measurements=measurements,
            features=tuple(Feature(**f) for f in data2["features"]),
            files=files,
            stdout_tail=(header + "\n" + script_out)[-MAX_STDOUT_TAIL:],
            duration_s=time.monotonic() - t0,
        )

    @staticmethod
    def _write_mesh_report(out_dir: Path, report: dict[str, Any], files: dict[str, str]) -> None:
        """Parent-written, like the source copy: the cleanup counts for the geometry report."""
        target = out_dir / MESH_REPORT_FILE
        try:
            safe_fs.write_new_file(target, json.dumps(report, indent=2).encode("utf-8"), 0o644)
        except OSError:
            return
        files["mesh_report"] = str(target)

    @staticmethod
    def _write_source(out_dir: Path, source: str, files: dict[str, str]) -> None:
        """Parent-written copy of the source; only after the sandbox ended, never via a link."""
        target = out_dir / MODEL_FILE
        try:
            try:
                st = os.lstat(target)
            except FileNotFoundError:
                pass
            else:
                if stat.S_ISDIR(st.st_mode):
                    return
                os.unlink(target)  # removes a link/FIFO itself, never follows or opens it
            safe_fs.write_new_file(target, source.encode("utf-8"), 0o644)
        except OSError:
            return
        files["source"] = str(target)

    # ------------------------------------------------------------------ queries

    def measure(self, model: Path) -> Measurements:
        with tempfile.TemporaryDirectory(prefix="cadai-measure-") as tmp:
            scratch = Path(tmp)
            data = self._run_simple(self._simple_job("measure", model, scratch), scratch)
        return Measurements(**data["measurements"])

    def features(self, model: Path) -> tuple[Feature, ...]:
        with tempfile.TemporaryDirectory(prefix="cadai-features-") as tmp:
            scratch = Path(tmp)
            data = self._run_simple(self._simple_job("features", model, scratch), scratch)
        return tuple(Feature(**f) for f in data["features"])

    #: Pictures the user supplies: refused above this many pixels (a decompression bomb is a
    #: small file with an enormous canvas); the long side of the answer is at most 1092 px.
    MAX_PREVIEW_PIXELS = 80_000_000

    def preview_image(self, src: Path, out: Path, max_side: int = 1092) -> dict[str, Any]:
        """Re-encode an untrusted picture as a small PNG/JPEG at ``out`` (extension added by the
        caller from ``mime``); returns ``{size, orig, format, frames, mime}``. The picture is
        opened only inside the sandbox; EXIF and every other metadata block is dropped there."""
        with tempfile.TemporaryDirectory(prefix="cadai-image-") as tmp:
            scratch = Path(tmp)
            local = scratch / "input.bin"
            try:
                safe_fs.copy_regular_file(Path(src), local, MAX_ARTIFACT_BYTES, single_link=False)
            except FileNotFoundError as exc:
                raise BackendError(f"image file not found: {src}") from exc
            except safe_fs.UnsafeFile as exc:
                raise BackendError(f"image file rejected: {exc}") from exc
            result = scratch / "preview.out"
            job = {
                "task": "image_preview",
                "input_path": str(local),
                "out_path": str(result),
                "max_side": int(max_side),
                "max_pixels": self.MAX_PREVIEW_PIXELS,
            }
            data = self._run_simple(job, scratch, timeout_s=60.0)
            magic = JPEG_MAGIC if data["mime"] == "image/jpeg" else PNG_MAGIC
            self._deliver(result, Path(out), MAX_PNG_BYTES, magic)
        return {k: data[k] for k in ("size", "orig", "format", "frames", "mime")}

    def render(self, model: Path, out_png: Path, request: RenderRequest) -> Path:
        out_png = Path(out_png)
        with tempfile.TemporaryDirectory(prefix="cadai-render-") as tmp:
            scratch = Path(tmp)
            png = scratch / "sheet.png"
            job = self._simple_job(
                "render",
                model,
                scratch,
                views=[v.value for v in request.views]
                + [
                    _job_view(
                        {
                            "label": c.name,
                            "toward": c.direction,
                            "up": c.up,
                            "section": c.section,
                            "focus": c.focus,
                        }
                    )
                    for c in request.custom_views
                ],
                max_side_px=request.max_side_px,
                section_plane=[list(request.section_plane[0]), list(request.section_plane[1])]
                if request.section_plane
                else None,
                show_dimensions=request.show_dimensions,
                png_path=str(png),
            )
            self._run_simple(job, scratch)
            out_png.parent.mkdir(parents=True, exist_ok=True)
            self._deliver(png, out_png, MAX_PNG_BYTES, PNG_MAGIC)
        return out_png

    def render_sheet(
        self,
        model: Path,
        out_png: Path | None,
        views: Sequence[str | Mapping[str, Any]],
        *,
        max_side_px: int = 1092,
        probes: Sequence[Mapping[str, Any]] = (),
        report_cell: int | None = None,
        annotate: bool = True,
    ) -> dict[str, Any]:
        """Render named or custom views (each ``{"label", "toward", "up"?, "section"?:
        [point, normal]}``) into one sheet, and answer the visibility ``probes``.

        A probe is ``{"id", "kind": "mouth" | "surface", "points": [[x, y, z], ...]}``: it
        is seen from a view when the depth buffer of that very render shows the point
        free ("mouth": an opening) or on a surface ("surface"). With ``out_png=None`` only
        the probes are answered (no picture). ``annotate`` adds the axis triad, the Z=0
        outline and the size labels. Returns ``{"size", "visible", "ppm", "failed"}``
        (``ppm``: pixels per mm in a tile of ``report_cell`` pixels).
        """
        if not views or len(views) > MAX_VIEWS:
            raise BackendError(f"between 1 and {MAX_VIEWS} views are needed")
        if len(probes) > MAX_PROBES or any(len(p["points"]) > MAX_PROBE_POINTS for p in probes):
            raise BackendError("too many probes")
        job_views: list[Any] = [v if isinstance(v, str) else _job_view(v) for v in views]
        with tempfile.TemporaryDirectory(prefix="cadai-render-") as tmp:
            scratch = Path(tmp)
            png = scratch / "sheet.png"
            job = self._simple_job(
                "render",
                model,
                scratch,
                views=job_views,
                max_side_px=max_side_px,
                section_plane=None,
                show_dimensions=annotate,
                png_path=str(png) if out_png is not None else None,
                probes=[
                    {
                        "id": str(p["id"]),
                        "kind": "mouth" if p.get("kind") == "mouth" else "surface",
                        "points": [[float(c) for c in pt] for pt in p["points"]],
                    }
                    for p in probes
                ],
                report_cell=report_cell,
            )
            data = self._run_simple(job, scratch)
            if out_png is not None:
                Path(out_png).parent.mkdir(parents=True, exist_ok=True)
                self._deliver(png, Path(out_png), MAX_PNG_BYTES, PNG_MAGIC)
        return {k: data[k] for k in ("size", "visible", "ppm", "failed") if k in data}

    def to_glb(self, model: Path, out_glb: Path) -> Path:
        out_glb = Path(out_glb)
        with tempfile.TemporaryDirectory(prefix="cadai-glb-") as tmp:
            scratch = Path(tmp)
            glb = scratch / "model.glb"
            job = self._simple_job("to_glb", model, scratch, glb_path=str(glb))
            data, run = self._worker(job, scratch, write_dirs=(), timeout_s=120.0)
            if data is None or not data["ok"]:
                raise BackendError(
                    self._failure(run, 120.0) if data is None else _trim(data.get("error", ""))
                )
            out_glb.parent.mkdir(parents=True, exist_ok=True)
            self._deliver(glb, out_glb, MAX_ARTIFACT_BYTES, GLB_MAGIC)
        return out_glb

    @staticmethod
    def _deliver(src: Path, dst: Path, max_bytes: int, magic: bytes) -> None:
        try:
            safe_fs.deliver_file(src, dst, max_bytes, magic)
        except safe_fs.UnsafeFile as exc:
            raise BackendError(f"worker output rejected: {exc}") from exc
