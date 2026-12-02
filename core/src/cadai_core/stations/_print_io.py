"""What the print stations (PRINTABILITY, SLICE, FEEDBACK) and DELIVER share.

* the slicer provider (a callable that returns a ready backend or says why not),
* the run option ``print`` (model-only mode),
* the artifacts of the print stations and how later stations read them,
* the FEEDBACK decision record that survives a re-run (it lives in the gate of a FEEDBACK
  attempt, which the engine keeps as evidence even after the attempt is superseded).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from cadai_core.backends.api import SlicerBackend, SliceReport
from cadai_core.contracts import (
    Artifact,
    ArtifactKind,
    Run,
    StationId,
)
from cadai_core.line.api import StationContext
from cadai_core.printing import PrintabilityReport

from ._brief_io import UpstreamError

SlicerProvider = Callable[[], SlicerBackend]

OPTIONS_WORK_ID = "options"
SKIPPED_MODEL_ONLY = "Kullanıcı yalnızca model istedi"

ROLE_PRINTABILITY = "printability"
ROLE_HEATMAP = "printability_heatmap"
ROLE_SETUP = "print_setup"
ROLE_SLICE = "slice"
ROLE_SLICE_MD = "slice_md"
ROLE_FEEDBACK = "feedback"

DECISION_CHECK = "feedback.decision"
MAX_FEEDBACK_ROUNDS = 3


class SlicerNotReady(RuntimeError):
    """No usable slicer: none installed, none active, or its profiles cannot be loaded."""


def manager_provider(manager: Any) -> SlicerProvider:
    """A provider over a ``SlicerManager``: the backend of the active version, or ``SlicerNotReady``."""
    from cadai_core.slicer._http import NetworkUnavailable
    from cadai_core.slicer.manager import SlicerManagerError

    def provide() -> SlicerBackend:
        try:
            return manager.backend()
        except (SlicerManagerError, NetworkUnavailable, OSError) as exc:
            raise SlicerNotReady(str(exc)) from exc

    return provide


# --------------------------------------------------------------------------- run options


def parse_options(text: str) -> dict[str, Any]:
    """The run options a submission holds (``{"print": false}``); damaged text means defaults."""
    try:
        data = json.loads(text)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def print_requested(ctx: StationContext) -> bool:
    """PRINTABILITY only (its own submission): did the user ask for printing? Default yes."""
    art = ctx.submission(OPTIONS_WORK_ID)
    if art is None:
        return True
    try:
        options = parse_options(ctx.artifact_path(art).read_text("utf-8"))
    except OSError:
        return True
    return options.get("print", True) is not False


def model_only(run: Run) -> bool:
    """Downstream stations: was PRINTABILITY skipped because the user wanted the model only?"""
    latest = run.station(StationId.PRINTABILITY).latest
    return latest is not None and latest.skipped_reason == SKIPPED_MODEL_ONLY


# --------------------------------------------------------------------------- artifacts


def last_artifact(
    ctx: StationContext, kind: ArtifactKind, station: StationId, role: str
) -> Artifact | None:
    found = [a for a in ctx.artifacts(kind, station=station) if a.meta.get("role") == role]
    return found[-1] if found else None


def load_printability(ctx: StationContext) -> tuple[PrintabilityReport, Artifact]:
    art = last_artifact(ctx, ArtifactKind.REPORT, StationId.PRINTABILITY, ROLE_PRINTABILITY)
    if art is None:
        raise UpstreamError("the printability station did not publish its report")
    try:
        text = ctx.artifact_path(art).read_text("utf-8")
        return PrintabilityReport.model_validate_json(text), art
    except (OSError, ValueError, ValidationError) as exc:
        raise UpstreamError(f"printability report {art.id} is unreadable: {exc}") from exc


class SliceDoc(BaseModel):
    """``slice.json``: what the slice did and what was checked, as later stations read it."""

    model_config = ConfigDict(extra="forbid")

    schema_version: int = 1
    report: SliceReport
    slicer_version: str
    machine: str
    filament: str
    process: str
    bed_type: str
    #: Overrides really handed to the slicer, and why each one is there.
    overrides: dict[str, Any]
    override_reasons: dict[str, str]
    orientation_rpy_deg: tuple[float, float, float] | None
    stl_sha256: str
    gcode_sha256: str
    #: ``backend.verify`` found no difference between the G-code and the profiles.
    verified: bool
    mismatches: list[dict[str, Any]]
    warnings: list[str]
    height_mm: float
    layer_height_mm: float


def load_slice(ctx: StationContext) -> tuple[SliceDoc, Artifact]:
    art = last_artifact(ctx, ArtifactKind.REPORT, StationId.SLICE, ROLE_SLICE)
    if art is None:
        raise UpstreamError("the slice station did not publish its report")
    try:
        return SliceDoc.model_validate_json(ctx.artifact_path(art).read_text("utf-8")), art
    except (OSError, ValueError, ValidationError) as exc:
        raise UpstreamError(f"slice report {art.id} is unreadable: {exc}") from exc


# --------------------------------------------------------------------------- feedback history


@dataclass(frozen=True)
class AcceptedSuggestion:
    id: str
    kind: str  # "setting" | "orientation" | "design"
    title: str
    change: dict[str, Any]
    round: int
    #: How many BUILD attempts existed when it was accepted (a design change is applied once
    #: a later one exists).
    build_attempts: int


def decisions(run: Run) -> list[dict[str, Any]]:
    """Every FEEDBACK decision of this run, oldest first, superseded attempts included."""
    out: list[dict[str, Any]] = []
    for attempt in run.station(StationId.FEEDBACK).attempts:
        if attempt.gate is None:
            continue
        for check in attempt.gate.checks:
            if check.id == DECISION_CHECK and isinstance(check.actual, dict):
                out.append(check.actual)
    return out


def accepted_suggestions(run: Run) -> list[AcceptedSuggestion]:
    out: list[AcceptedSuggestion] = []
    for rec in decisions(run):
        if rec.get("decision") != "apply":
            continue
        for s in rec.get("accepted", []):
            out.append(
                AcceptedSuggestion(
                    id=s["id"],
                    kind=s["kind"],
                    title=s.get("title", s["id"]),
                    change=s.get("change", {}),
                    round=int(rec.get("round", 0)),
                    build_attempts=int(rec.get("build_attempts", 0)),
                )
            )
    return out


def accepted_overrides(run: Run) -> dict[str, tuple[Any, str]]:
    """Settings the user accepted from FEEDBACK: ``key -> (value, title)``, later ones win."""
    out: dict[str, tuple[Any, str]] = {}
    for s in accepted_suggestions(run):
        if s.kind != "setting" or "key" not in s.change:
            continue
        out[s.change["key"]] = (s.change["value"], s.title)
        for key, value in (s.change.get("also") or {}).items():
            out[key] = (value, s.title)
    return out


def accepted_orientation(run: Run) -> tuple[tuple[float, float, float], str] | None:
    """The last orientation the user accepted from FEEDBACK: ``(rpy_deg, title)``."""
    last = None
    for s in accepted_suggestions(run):
        if s.kind == "orientation" and "rpy_deg" in s.change:
            last = (tuple(float(v) for v in s.change["rpy_deg"]), s.title)
    return last  # type: ignore[return-value]


def same_rpy(a: tuple[float, ...] | list[float], b: tuple[float, ...] | list[float]) -> bool:
    return len(a) == len(b) and all(abs(x - y) < 1e-6 for x, y in zip(a, b, strict=True))
