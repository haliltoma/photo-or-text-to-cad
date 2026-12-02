"""Station and engine interfaces.

The engine owns ordering, halting, retries and persistence. Stations own the work and
the checks. A station never decides whether the line continues: it reports an outcome
and the engine applies the rules.

Engine rules (PRD section 6) that every implementation must satisfy:

R1  Stations run strictly in STATION_ORDER. Station N starts only when stations
    0..N-1 are PASSED or SKIPPED.
R2  A station whose gate did not pass becomes FAILED and the run becomes HALTED.
    Nothing downstream runs.
R3  A station that returns questions becomes WAITING_USER and the run becomes
    WAITING_USER. Nothing downstream runs until answers arrive and the station is
    retried.
R4  After a failed gate the engine re-attempts automatically only if the outcome was
    ``auto_fixable`` and fewer than ``policy.max_auto_retries`` automatic re-attempts
    were made for this station since it last passed or was manually retried.
R5  ``retry(station)`` and ``rerun_from(station)`` re-run that station and everything
    after it. Stations before it keep their status and evidence untouched.
R6  Evidence is append-only: attempts are never deleted. When a station is re-run, its
    earlier attempts and all attempts of downstream stations get ``current=False``;
    downstream stations return to PENDING.
R7  An exception inside a station is a FAILED attempt with ``error`` set (and no gate);
    it halts the run like R2 and is never auto-retried.
R8  Every state change bumps ``Run.revision`` by one, appends events with strictly
    increasing ``seq``, and is persisted before the event is published.
R9  A run is COMPLETED only when every station is PASSED, PASSED_WAIVED or SKIPPED.
R10 ``max_attempts_per_station`` is a hard cap; exceeding it raises and changes nothing.
R11 ``waive(station, check_ids, reason)`` is valid only when the run is HALTED at that
    station because its gate failed (not because of an ``error``). Every listed check
    must be a blocking check of the current attempt and be ``waivable``. If, after
    adding the waivers, every blocking check is waived, the station becomes
    PASSED_WAIVED and the run can advance; otherwise the station stays FAILED with the
    waivers recorded. Waivers are evidence (R6) and are superseded with their attempt.
    Anything else raises and changes nothing. A fully waived run stays HALTED until
    ``advance`` is called. Stations must never mark ROUTE checks as waivable.
R12 A station that returns ``work`` becomes WAITING_AGENT and the run becomes
    WAITING_AGENT; nothing downstream runs. ``submit(station, work_id, content)`` stores
    the content as a SUBMISSION artifact (append-only, versioned; the latest per
    (station, work_id) is the current one) and never runs anything by itself. It is
    valid for any station while the run is IDLE, HALTED, WAITING_USER or WAITING_AGENT
    (so the AI can hand in a brief before ANALYSIS asks, or corrected source before a
    re-run), and invalid while RUNNING, COMPLETED or CANCELLED. ``advance`` on a
    WAITING_AGENT run retries the waiting station; if it still returns ``work`` the run
    stays WAITING_AGENT (this is not a failed attempt and never counts toward the
    automatic retry limit, but it does count toward ``max_attempts_per_station``).
    Submissions of a station survive ``rerun_from`` (they are inputs, not evidence of an
    attempt); a station always reads the latest.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol

from cadai_core.contracts import (
    Artifact,
    ArtifactKind,
    Event,
    LinePolicy,
    Route,
    Run,
    StationId,
    StationOutcome,
)


class StationContext(Protocol):
    """What a station may see and do during one attempt."""

    @property
    def run(self) -> Run:
        """Snapshot of the run at the start of this attempt."""

    @property
    def attempt(self) -> int: ...

    @property
    def attempt_dir(self) -> Path:
        """Existing, empty directory for this attempt's files (inside the run directory)."""

    @property
    def answers(self) -> Mapping[str, str]:
        """User answers keyed by Question.id, accumulated over the run."""

    def artifacts(
        self, kind: ArtifactKind | None = None, station: StationId | None = None
    ) -> tuple[Artifact, ...]:
        """Current (non-superseded) artifacts of upstream stations, oldest first."""

    def submission(self, work_id: str) -> Artifact | None:
        """Latest SUBMISSION artifact the AI handed in for this station's ``work_id``."""

    def inputs(self) -> tuple[Artifact, ...]:
        """What the user supplied for this run (INPUT_TEXT / INPUT_IMAGE / INPUT_FILE),
        oldest first. Available to every station, including INTAKE."""

    def artifact_path(self, artifact: Artifact) -> Path:
        """Absolute path of an artifact on disk."""

    def add_artifact(
        self, path: Path, kind: ArtifactKind, meta: Mapping[str, Any] | None = None
    ) -> Artifact:
        """Register a file that lives under ``attempt_dir``. Hashes it and records it."""

    def progress(self, message: str, fraction: float | None = None) -> None:
        """Emit a STATION_PROGRESS event. Cheap; safe to call often."""

    def set_route(self, route: Route) -> None:
        """Only the ROUTE station may call this."""


class Station(ABC):
    """One station on the line. Implementations must be stateless between attempts."""

    id: StationId

    @abstractmethod
    def run(self, ctx: StationContext) -> StationOutcome:
        """Do the work and return the outcome. May block; the engine runs it off-thread."""


class EventSink(Protocol):
    def __call__(self, event: Event) -> None: ...


class LineEngine(ABC):
    """Drives runs down the line. One engine instance serves many runs."""

    @abstractmethod
    def __init__(
        self,
        store: Any,  # cadai_core.store.ProjectStore
        stations: Mapping[StationId, Station],
        policy: LinePolicy | None = None,
        clock: Callable[[], Any] | None = None,
    ) -> None: ...

    @abstractmethod
    def create_run(self, project_id: str) -> Run:
        """Create an IDLE run with all stations PENDING."""

    @abstractmethod
    def advance(self, run_id: str) -> Run:
        """Run stations in order until the line completes, halts or waits for the user.

        Synchronous: returns the run in its resting state. Calling it on a HALTED or
        WAITING_USER run without a retry/answer is a no-op that returns the run as is.
        """

    @abstractmethod
    def retry(self, run_id: str, station: StationId | None = None) -> Run:
        """Re-run from ``station`` (default: the station the run is halted at), then advance."""

    @abstractmethod
    def rerun_from(self, run_id: str, station: StationId) -> Run:
        """Invalidate ``station`` and everything downstream (R5, R6), then advance."""

    @abstractmethod
    def answer(self, run_id: str, answers: Mapping[str, str]) -> Run:
        """Record user answers and retry the waiting station."""

    @abstractmethod
    def submit(self, run_id: str, station: StationId, work_id: str, content: str) -> Run:
        """Store AI-supplied work for a station (R12). Does not advance."""

    @abstractmethod
    def waive(self, run_id: str, station: StationId, check_ids: Sequence[str], reason: str) -> Run:
        """Record the user's acceptance of blocking checks (R11). Does not advance."""

    @abstractmethod
    def cancel(self, run_id: str) -> Run: ...

    @abstractmethod
    def get(self, run_id: str) -> Run: ...

    @abstractmethod
    def events(self, run_id: str, after_seq: int = 0) -> tuple[Event, ...]:
        """Persisted events with seq > after_seq, in order (for SSE replay)."""

    @abstractmethod
    def subscribe(self, sink: EventSink) -> Callable[[], None]:
        """Receive every event after it is persisted. Returns an unsubscribe function."""
