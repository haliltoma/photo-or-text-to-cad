"""Shared contracts for the cadai-maker factory line.

Everything that crosses a boundary (engine <-> station, daemon <-> UI, daemon <-> MCP,
disk) is defined here. These models are the single source of truth: other modules
import them and must not redefine their shape.

Design rules encoded here (PRD section 6):

* A check is exactly one of passed / failed / not_checked. "not_checked" is never
  reported as passed.
* A gate passes only when every *required* check passed. A required check that is
  failed or not_checked fails the gate.
* A station that did not pass its gate stops the line.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION = 3


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# --------------------------------------------------------------------------- stations


class StationId(StrEnum):
    """The eleven stations, in line order."""

    INTAKE = "intake"
    ANALYSIS = "analysis"
    ROUTE = "route"
    BUILD = "build"
    NUMERIC_VERIFY = "numeric_verify"
    VISUAL_VERIFY = "visual_verify"
    MESH_PREP = "mesh_prep"
    PRINTABILITY = "printability"
    SLICE = "slice"
    FEEDBACK = "feedback"
    DELIVER = "deliver"


STATION_ORDER: tuple[StationId, ...] = tuple(StationId)


class StationStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    PASSED = "passed"
    #: The gate failed, but the user knowingly accepted every blocking check (see Waiver).
    PASSED_WAIVED = "passed_waived"
    FAILED = "failed"
    WAITING_USER = "waiting_user"
    #: The station needs work only the AI can supply (a brief, model source, a verdict).
    WAITING_AGENT = "waiting_agent"
    SKIPPED = "skipped"


#: Statuses that let the line move on to the next station.
ADVANCING: frozenset[StationStatus] = frozenset(
    {StationStatus.PASSED, StationStatus.PASSED_WAIVED, StationStatus.SKIPPED}
)


class RunStatus(StrEnum):
    IDLE = "idle"  # created, nothing started
    RUNNING = "running"
    HALTED = "halted"  # a gate failed; needs a fix + retry
    WAITING_USER = "waiting_user"  # a station asked the user something
    WAITING_AGENT = "waiting_agent"  # a station asked the AI for work
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class Route(StrEnum):
    """How the model is produced (decided by the ROUTE station)."""

    PARAMETRIC = "parametric"
    IMAGE_TO_3D = "image_to_3d"
    PHOTOGRAMMETRY = "photogrammetry"
    EXISTING_FILE = "existing_file"


# --------------------------------------------------------------------------- checks and gates


class CheckStatus(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    NOT_CHECKED = "not_checked"


class Check(_Model):
    """One measured fact compared against an expectation."""

    id: str = Field(min_length=1, description="Stable id, e.g. 'volume' or 'hole.2.position'")
    label: str = Field(description="Short human label shown in the UI")
    status: CheckStatus
    required: bool = True
    expected: Any | None = None
    actual: Any | None = None
    tolerance: Any | None = None
    unit: str | None = None
    message: str | None = Field(default=None, description="Why it failed or was not checked")
    fix_hint: str | None = Field(default=None, description="Concrete next step for the fixer")
    #: Station where the fix must be applied (a wrong hole is found in NUMERIC_VERIFY but
    #: fixed in BUILD). None means "this station".
    fix_station: StationId | None = None
    #: True if a user may knowingly accept this check when it does not pass. Stations set
    #: this only where acceptance is legitimate (a cosmetic warning), never for checks
    #: whose failure means the output is wrong or unsafe.
    waivable: bool = False

    @model_validator(mode="after")
    def _explain_non_pass(self) -> Check:
        if self.status is not CheckStatus.PASSED and not self.message:
            raise ValueError(f"check {self.id!r}: a failed or not_checked check needs a message")
        return self


class GateStatus(StrEnum):
    PASSED = "passed"
    FAILED = "failed"


class GateResult(_Model):
    """Outcome of a station's quality gate. Status is derived, never asserted."""

    checks: tuple[Check, ...]
    summary: str = Field(description="One sentence; shown in the UI and returned to the AI")

    @property
    def blocking(self) -> tuple[Check, ...]:
        """Required checks that did not pass (failed OR not_checked)."""
        return tuple(c for c in self.checks if c.required and c.status is not CheckStatus.PASSED)

    @property
    def status(self) -> GateStatus:
        return GateStatus.FAILED if self.blocking else GateStatus.PASSED

    @property
    def passed(self) -> bool:
        return self.status is GateStatus.PASSED

    @model_validator(mode="after")
    def _unique_ids(self) -> GateResult:
        ids = [c.id for c in self.checks]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate check ids in gate")
        return self


# --------------------------------------------------------------------------- artifacts


class ArtifactKind(StrEnum):
    INPUT_TEXT = "input_text"
    INPUT_IMAGE = "input_image"
    INPUT_FILE = "input_file"
    DESIGN_BRIEF = "design_brief"
    CAD_SOURCE = "cad_source"
    STEP = "step"
    STL = "stl"
    THREEMF = "3mf"
    GLB = "glb"
    RENDER = "render"
    GCODE = "gcode"
    REPORT = "report"
    LOG = "log"
    SUBMISSION = "submission"


class Artifact(_Model):
    """A file produced or consumed by a station. Files never travel inline."""

    id: str
    kind: ArtifactKind
    path: str = Field(description="Path relative to the run directory, POSIX separators")
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(ge=0)
    station: StationId
    attempt: int = Field(ge=1)
    meta: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _relative_path(self) -> Artifact:
        if self.path.startswith(("/", "\\")) or ".." in self.path.split("/") or ":" in self.path:
            raise ValueError("artifact path must be relative to the run directory")
        return self


# --------------------------------------------------------------------------- station outcome / state


class Question(_Model):
    """Something only the user can answer; puts the station in WAITING_USER."""

    id: str
    text: str
    options: tuple[str, ...] = ()
    unit: str | None = None


class WorkKind(StrEnum):
    DESIGN_BRIEF = "design_brief"  # JSON of cadai_core.brief.DesignBrief
    MODEL_SOURCE = "model_source"  # Python source following the geometry backend's contract
    VISUAL_VERDICT = "visual_verdict"  # JSON verdict after looking at the renders
    OTHER = "other"


class WorkRequest(_Model):
    """Work a station needs from the AI; puts the station in WAITING_AGENT."""

    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$", description="Stable per station")
    kind: WorkKind
    #: Short and exact: what to submit and in which form. Shown to the AI verbatim.
    instructions: str = Field(min_length=1, max_length=1200)


class StationOutcome(_Model):
    """What a station returns to the engine.

    Exactly one of: ``gate`` (the station ran its checks), ``questions`` (it needs the
    user), ``work`` (it needs the AI), or ``skipped_reason`` (it does not apply to this
    run's route).
    """

    gate: GateResult | None = None
    questions: tuple[Question, ...] = ()
    work: tuple[WorkRequest, ...] = ()
    skipped_reason: str | None = None
    artifacts: tuple[Artifact, ...] = ()
    #: True if the station believes another automatic attempt could fix a failed gate.
    auto_fixable: bool = False

    @model_validator(mode="after")
    def _exactly_one(self) -> StationOutcome:
        given = [
            self.gate is not None,
            bool(self.questions),
            bool(self.work),
            self.skipped_reason is not None,
        ]
        if sum(given) != 1:
            raise ValueError(
                "outcome needs exactly one of gate / questions / work / skipped_reason"
            )
        return self


class Waiver(_Model):
    """A user's recorded decision to accept one non-passing check. Only a human waives:
    this is exposed to the UI, never to the AI tools."""

    check_id: str
    reason: str = Field(min_length=3, description="Why the user accepted it, in their words")
    at: datetime


class AttemptRecord(_Model):
    """Immutable evidence of one attempt at a station. Never deleted."""

    attempt: int = Field(ge=1)
    started_at: datetime
    finished_at: datetime | None = None
    status: StationStatus
    gate: GateResult | None = None
    questions: tuple[Question, ...] = ()
    work: tuple[WorkRequest, ...] = ()
    skipped_reason: str | None = None
    error: str | None = Field(default=None, description="Unexpected crash, not a gate failure")
    artifact_ids: tuple[str, ...] = ()
    #: Accepted blocking checks. The station is PASSED_WAIVED once every blocking check
    #: is listed here; with only some of them listed it stays FAILED.
    waivers: tuple[Waiver, ...] = ()
    #: False once a re-run from an upstream station superseded this attempt.
    current: bool = True


class StationState(_Model):
    id: StationId
    status: StationStatus = StationStatus.PENDING
    attempts: tuple[AttemptRecord, ...] = ()

    @property
    def latest(self) -> AttemptRecord | None:
        return self.attempts[-1] if self.attempts else None


class Run(_Model):
    """One trip of one design down the line."""

    schema_version: int = SCHEMA_VERSION
    id: str
    project_id: str
    created_at: datetime
    status: RunStatus = RunStatus.IDLE
    route: Route | None = None
    stations: tuple[StationState, ...]
    #: Monotonic counter bumped on every state change; UI and AI use it to detect staleness.
    revision: int = Field(default=0, ge=0)
    last_event_seq: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def _all_stations_in_order(self) -> Run:
        if tuple(s.id for s in self.stations) != STATION_ORDER:
            raise ValueError("run must contain all stations in line order")
        return self

    def station(self, station_id: StationId) -> StationState:
        return self.stations[STATION_ORDER.index(station_id)]

    @property
    def halted_at(self) -> StationId | None:
        """First station that blocks the line, if any."""
        for s in self.stations:
            if s.status in (
                StationStatus.FAILED,
                StationStatus.WAITING_USER,
                StationStatus.WAITING_AGENT,
            ):
                return s.id
        return None


class Project(_Model):
    schema_version: int = SCHEMA_VERSION
    id: str
    name: str
    created_at: datetime
    run_ids: tuple[str, ...] = ()


# --------------------------------------------------------------------------- events


class EventType(StrEnum):
    RUN_CREATED = "run_created"
    RUN_STATUS = "run_status"
    STATION_STARTED = "station_started"
    STATION_PROGRESS = "station_progress"
    STATION_FINISHED = "station_finished"
    ARTIFACT_ADDED = "artifact_added"
    STATION_WAIVED = "station_waived"
    SUBMISSION_ADDED = "submission_added"
    RUN_INVALIDATED = "run_invalidated"  # re-run from a station superseded downstream attempts


class Event(_Model):
    """Append-only log entry. ``seq`` is strictly increasing per run, starting at 1."""

    seq: int = Field(ge=1)
    run_id: str
    type: EventType
    at: datetime
    station: StationId | None = None
    attempt: int | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


# --------------------------------------------------------------------------- engine policy


class LinePolicy(_Model):
    """Tunable line behaviour (PRD section 6, 'Hat kuralları')."""

    #: Automatic re-attempts after a failed gate, only when the outcome is auto_fixable.
    max_auto_retries: int = Field(default=2, ge=0, le=10)
    #: Hard cap on attempts per station per run, automatic or manual.
    max_attempts_per_station: int = Field(default=20, ge=1)


def new_run_stations() -> tuple[StationState, ...]:
    return tuple(StationState(id=s) for s in STATION_ORDER)
