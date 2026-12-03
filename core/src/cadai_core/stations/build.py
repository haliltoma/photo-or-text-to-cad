"""BUILD station: the AI's model source becomes a verified-to-exist solid and its files.

The station asks the AI for model source (``model_source``), runs it in the geometry backend's
sandbox with the brief's parameters, and gates on four facts: the sandbox was a strong one,
the script ran, the solid count fits the brief, and the mesh files exist. It never judges the
geometry against the brief's numbers: that is NUMERIC_VERIFY, which reads what this station
publishes (``load_built``).
"""

from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cadai_core.stations._text_y as T
from cadai_core.backends.api import BuildResult, Feature, GeometryBackend, Measurements
from cadai_core.backends.sandbox import LIMITED_WARNING_TR
from cadai_core.brief import DesignBrief
from cadai_core.contracts import (
    Artifact,
    ArtifactKind,
    Check,
    CheckStatus,
    GateResult,
    StationId,
    StationOutcome,
    WorkKind,
    WorkRequest,
)
from cadai_core.line.api import Station, StationContext
from cadai_core.verify.messages import poss

from ._brief_io import UpstreamError, brief_artifact, brief_params, load_brief, read_json

WORK_ID = "model_source"
GEOMETRY_FILE = "geometry.json"
DEFAULT_TIMEOUT_S = 120.0
MAX_INSTRUCTION_CHARS = 1200
_HEADER = re.compile(r"\[sandbox=(\w+)\]")

_KINDS = {
    "source": ArtifactKind.CAD_SOURCE,
    "step": ArtifactKind.STEP,
    "stl": ArtifactKind.STL,
    "glb": ArtifactKind.GLB,
}


# --------------------------------------------------------------------------- what BUILD publishes


@dataclass(frozen=True)
class BuiltModel:
    """The current BUILD output, as the later stations read it."""

    measurements: Measurements
    features: tuple[Feature, ...]
    source: Artifact
    step: Artifact
    stl: Artifact
    glb: Artifact | None
    report: Artifact


def _last(ctx: StationContext, kind: ArtifactKind, role: str | None = None) -> Artifact | None:
    found = [
        a
        for a in ctx.artifacts(kind, station=StationId.BUILD)
        if role is None or a.meta.get("role") == role
    ]
    return found[-1] if found else None


def load_built(ctx: StationContext) -> BuiltModel:
    """Read the BUILD artifacts of the current run (raises ``UpstreamError`` if incomplete)."""
    report = _last(ctx, ArtifactKind.REPORT, "geometry")
    source, step, stl = (_last(ctx, _KINDS[k]) for k in ("source", "step", "stl"))
    if report is None or source is None or step is None or stl is None:
        raise UpstreamError("the build station did not publish its model files")
    data = read_json(ctx, report)
    try:
        measurements = Measurements.model_validate(data["measurements"])
        features = tuple(Feature.model_validate(f) for f in data["features"])
    except (KeyError, ValueError) as exc:
        raise UpstreamError(f"geometry report {report.id} is unreadable: {exc}") from exc
    return BuiltModel(measurements, features, source, step, stl, _last(ctx, _KINDS["glb"]), report)


# --------------------------------------------------------------------------- PARAMS pre-check


def _declared_params(source: str) -> tuple[set[str] | None, bool]:
    """``(names, literal)``: the keys of a top-level literal ``PARAMS`` dict.

    ``(None, True)`` means the source does not parse (the backend reports that with its line
    number); ``(set(), False)`` means there is no usable ``PARAMS`` literal.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None, True
    for node in tree.body:
        targets = node.targets if isinstance(node, ast.Assign) else [getattr(node, "target", None)]
        if any(isinstance(t, ast.Name) and t.id == "PARAMS" for t in targets):
            try:
                value = ast.literal_eval(node.value) if node.value is not None else None
            except ValueError:
                return set(), False
            return (set(value), True) if isinstance(value, dict) else (set(), False)
    return set(), True


# --------------------------------------------------------------------------- the station


def _fail(cid: str, label: str, message: str, hint: str, **kw: Any) -> Check:
    return Check(
        id=cid,
        label=label,
        status=CheckStatus.FAILED,
        message=message,
        fix_hint=hint,
        fix_station=StationId.BUILD,
        waivable=False,
        **kw,
    )


def _ok(cid: str, label: str, **kw: Any) -> Check:
    return Check(id=cid, label=label, status=CheckStatus.PASSED, **kw)


def _fit(head: str, params: str, tail: str) -> str:
    """Join the pieces, shortening the parameter list so the whole fits the request limit."""
    text = head + params + tail
    if len(text) <= MAX_INSTRUCTION_CHARS:
        return text
    room = MAX_INSTRUCTION_CHARS - len(head) - len(tail) - len(" ...")
    return head + params[: max(room, 0)].rsplit(",", 1)[0] + " ..." + tail


class BuildStation(Station):
    """``timeout_s`` bounds one script run. The memory limit belongs to the backend (see
    ``Build123dBackend(memory_mb=...)`` and ``build_real_line(memory_mb=...)``)."""

    id = StationId.BUILD

    def __init__(self, backend: GeometryBackend, *, timeout_s: float = DEFAULT_TIMEOUT_S) -> None:
        if timeout_s <= 0:
            raise ValueError("timeout_s must be positive")
        self._backend = backend
        self._timeout_s = timeout_s

    # ------------------------------------------------------------------ request

    def _request(self, ctx: StationContext, brief: DesignBrief) -> StationOutcome:
        art = brief_artifact(ctx)
        values = brief_params(brief)
        listing = ", ".join(f"{k}={v:g}" for k, v in values.items()) or "(none)"
        head = (
            f"Write the build123d model source for the design brief (artifact {art.id}, read it "
            f"with line {{action:'view', run_id:'{ctx.run.id}', artifact_id:'{art.id}'}}). "
            "Read the contract first: project {action:'guide', topic:'model_source'}. "
            "Submit RAW Python (no markdown fences) with line submit, station=build, "
            "work_id=model_source. Top-level `PARAMS = {...}` must contain at least these names "
            "(extra names are fine); build the geometry from PARAMS (values in mm): "
        )
        tail = (
            f"\nPlacement: {brief.placement.description}\n"
            "Leave the solid in `result`. Compute the numbers first."
        )
        request = WorkRequest(
            id=WORK_ID,
            kind=WorkKind.MODEL_SOURCE,
            instructions=_fit(head, listing, tail),
        )
        return StationOutcome(work=(request,))

    # ------------------------------------------------------------------ run

    def run(self, ctx: StationContext) -> StationOutcome:
        brief = load_brief(ctx)
        submission = ctx.submission(WORK_ID)
        if submission is None:
            return self._request(ctx, brief)
        source = ctx.artifact_path(submission).read_text("utf-8")
        values = brief_params(brief)

        early = self._params_gate(source, values)
        if early is not None:
            return StationOutcome(gate=early)

        ctx.progress("Model kaynağı çalıştırılıyor", 0.1)
        out_dir = ctx.attempt_dir / "build"  # fresh per attempt: the backend wants it empty
        result = self._backend.build(
            source, out_dir, params=values or None, timeout_s=self._timeout_s
        )
        ctx.progress("Model ölçüldü", 0.8)

        checks = [self._sandbox_check(result)]
        files = {k: Path(v) for k, v in result.files.items() if Path(v).is_file()}
        artifacts: list[Artifact] = []
        if not result.ok or result.measurements is None:
            error = result.error or "unknown error"
            checks.append(
                _fail(
                    "build.ok",
                    T.LABEL_BUILD_OK,
                    T.build_failed(error, result.error_line),
                    T.build_failed_hint(error, result.error_line),
                )
            )
            if "source" in files:  # the failing source is evidence the user may want to read
                artifacts.append(ctx.add_artifact(files["source"], ArtifactKind.CAD_SOURCE))
            return StationOutcome(gate=self._gate(checks))

        checks.append(_ok("build.ok", T.LABEL_BUILD_OK))
        checks.append(self._solids_check(brief, result.measurements))
        missing = [n for n in ("stl", "glb", "step") if n not in files]
        checks.append(
            _fail("build.mesh", T.LABEL_MESH, T.mesh_missing(missing), T.MESH_HINT)
            if missing
            else _ok("build.mesh", T.LABEL_MESH)
        )
        mesh_report = self._read_mesh_report(files.get("mesh_report"))
        checks.append(self._clean_check(mesh_report, result.measurements))
        for key, kind in _KINDS.items():
            if key in files:
                artifacts.append(ctx.add_artifact(files[key], kind))
        report = ctx.attempt_dir / GEOMETRY_FILE
        report.write_text(
            json.dumps(
                {
                    "measurements": result.measurements.model_dump(mode="json"),
                    "features": [f.model_dump(mode="json") for f in result.features],
                    "params": values,
                    "mesh_clean": mesh_report,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        artifacts.append(ctx.add_artifact(report, ArtifactKind.REPORT, {"role": "geometry"}))
        return StationOutcome(gate=self._gate(checks), artifacts=tuple(artifacts))

    # ------------------------------------------------------------------ checks

    @staticmethod
    def _gate(checks: list[Check]) -> GateResult:
        bad = [c for c in checks if c.status is not CheckStatus.PASSED]
        summary = (
            f"Üretim: {len(checks)} kontrolün tümü geçti."
            if not bad
            else f"Üretim: {len(checks)} kontrolden {poss(len(bad))} kaldı: "
            + ", ".join(c.label for c in bad)
            + "."
        )
        return GateResult(checks=tuple(checks), summary=summary)

    @staticmethod
    def _params_gate(source: str, values: dict[str, float]) -> GateResult | None:
        if not values:
            return None
        declared, literal = _declared_params(source)
        if declared is None:
            return None  # a syntax error: the backend reports it with its line number
        missing = sorted(set(values) - declared)
        if literal and not missing:
            return None
        message = T.params_missing(missing) if literal else T.PARAMS_NOT_LITERAL
        check = _fail("build.params", T.LABEL_PARAMS, message, T.params_hint(values))
        return BuildStation._gate([check])

    def _sandbox_check(self, result: BuildResult) -> Check:
        sandbox = getattr(self._backend, "sandbox", None)
        mode = getattr(getattr(sandbox, "mode", None), "value", None)
        if mode is None:
            found = _HEADER.match(result.stdout_tail)  # the backend's header leads its tail
            mode = found.group(1) if found else None
        if mode is None:
            return Check(
                id="build.sandbox",
                label=T.LABEL_SANDBOX,
                status=CheckStatus.NOT_CHECKED,
                message=T.SANDBOX_UNKNOWN,
                fix_hint=T.SANDBOX_HINT,
                fix_station=StationId.BUILD,
            )
        if mode == "weak" and getattr(self._backend, "limited_acknowledged", False):
            # the user turned limited mode on in the app: the build is accepted, but every
            # report carries the warning (a non-required check shows up as "Uyarı")
            return Check(
                id="build.sandbox",
                label=T.LABEL_SANDBOX_LIMITED,
                status=CheckStatus.NOT_CHECKED,
                required=False,
                actual=mode,
                message=LIMITED_WARNING_TR,
            )
        if mode in ("weak", "none"):
            return _fail("build.sandbox", T.LABEL_SANDBOX, T.sandbox_weak(mode), T.SANDBOX_HINT)
        return _ok("build.sandbox", T.LABEL_SANDBOX, actual=mode)

    @staticmethod
    def _read_mesh_report(path: Path | None) -> dict[str, Any] | None:
        if path is None:
            return None
        try:
            data = json.loads(Path(path).read_text("utf-8"))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    @staticmethod
    def _clean_check(report: dict[str, Any] | None, m: Measurements) -> Check:
        """The exported STL, after the sandbox cleaned it, is closed under a strict test."""
        strict = report.get("strict") if report is not None else m.mesh_watertight
        if strict is True:
            note = None
            if report and report.get("degenerate_dropped"):
                note = T.MESH_CLEAN_NOTE.format(n=report["degenerate_dropped"])
            return _ok("build.mesh.clean", T.LABEL_MESH_CLEAN, **({"actual": note} if note else {}))
        return _fail(
            "build.mesh.clean",
            T.LABEL_MESH_CLEAN,
            T.mesh_not_closed(report, m.mesh_watertight),
            T.MESH_CLEAN_HINT,
        )

    @staticmethod
    def _solids_check(brief: DesignBrief, m: Measurements) -> Check:
        expected = brief.expectations.solids
        if m.solids >= 1 and m.solids == expected:
            return _ok("build.solids", T.LABEL_SOLIDS, expected=expected, actual=m.solids)
        return _fail(
            "build.solids",
            T.LABEL_SOLIDS,
            T.solids_wrong(expected, m.solids),
            T.solids_hint(expected, m.solids),
            expected=expected,
            actual=m.solids,
        )
