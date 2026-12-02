"""The line engine: ordering, halting, retries, evidence and persistence (rules R1-R11).

Concurrency: every run has a re-entrant lock that serialises ``advance``/``retry``/
``rerun_from``/``answer``/``waive``/``cancel`` for that run; different runs proceed in parallel.
``get`` and ``events`` never take it, so a UI can poll while a long station is running.
Stations execute on the calling thread (the daemon calls ``advance`` from a worker).

Persistence: a *commit* is one state change. It appends its events to the log, writes
``run.json`` with ``revision + 1`` and only then notifies subscribers (R8). Progress and
artifact events carry no state change: they take a ``seq`` but do not bump ``revision``.

``run.json`` is the commit point. If the second step fails in a live process, the events
just appended are cut off again (``truncate_events_after``) and the in-memory run stays as it
was; if the process dies between the two steps, opening the run discards the events of the
unfinished commit (``ProjectStore.recover_log``). Either way the log never holds two
commits with the same revision and ``seq`` stays gap-free.

Cancel: ``cancel`` never waits for a running station. It records the request, and the
operation that holds the run lock finishes the cancel when the station returns (its result
is discarded, the attempt is recorded as failed with error ``cancelled``). A station may
poll ``ctx.cancel_requested`` (an engine-level extra, not part of ``StationContext``).
"""

from __future__ import annotations

import logging
import re
import threading
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cadai_core.contracts import (
    ADVANCING,
    STATION_ORDER,
    Artifact,
    ArtifactKind,
    AttemptRecord,
    Event,
    EventType,
    LinePolicy,
    Question,
    Route,
    Run,
    RunStatus,
    StationId,
    StationOutcome,
    StationState,
    StationStatus,
    Waiver,
)
from cadai_core.line.api import EventSink, LineEngine, Station
from cadai_core.store import (
    SUBMISSION_MAX_BYTES,
    CorruptDataError,
    ProjectStore,
    StoreError,
    UnsafePathError,
)

log = logging.getLogger(__name__)

_ERROR_LIMIT = 2000
_TERMINAL = frozenset({RunStatus.COMPLETED, RunStatus.CANCELLED})
_INPUT_KINDS = frozenset(
    {ArtifactKind.INPUT_TEXT, ArtifactKind.INPUT_IMAGE, ArtifactKind.INPUT_FILE}
)
_MIN_REASON_CHARS = 3
_WORK_ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")
#: A run in these states refuses ``submit`` (R12).
_CANCELLED = "cancelled"
_NO_SUBMIT = frozenset({RunStatus.RUNNING, RunStatus.COMPLETED, RunStatus.CANCELLED})

_Ev = tuple[EventType, StationId | None, int | None, dict[str, Any]]


class LineError(RuntimeError):
    """Base class for engine errors."""


class InvalidOperation(LineError):
    """The operation does not make sense in the run's current state."""


class InvalidWaiver(InvalidOperation):
    """R11: the run is in the right state, but the requested checks cannot be waived."""


class InvalidSubmission(InvalidOperation):
    """R12: the run could take a submission, but this one is malformed (bad id, empty, too big)."""


class AttemptLimitError(LineError):
    """R10: ``max_attempts_per_station`` would be exceeded."""


class MissingStationError(LineError):
    """The run needs a station implementation that was not registered."""


@dataclass
class _RunCtl:
    run: Run
    seq: int
    lock: threading.RLock = field(default_factory=threading.RLock)
    seq_lock: threading.RLock = field(default_factory=threading.RLock)
    cancel: threading.Event = field(default_factory=threading.Event)
    #: Makes "set the cancel flag and try to take the run lock" atomic against "apply the
    #: cancel flag and release the run lock" (see ``Engine.cancel``).
    cancel_gate: threading.Lock = field(default_factory=threading.Lock)
    #: Automatic re-attempts per station since it last passed or was manually retried.
    auto_retries: dict[StationId, int] = field(default_factory=dict)


class _Context:
    """The ``StationContext`` implementation handed to a station for one attempt."""

    def __init__(
        self,
        engine: Engine,
        ctl: _RunCtl,
        run: Run,
        station: StationId,
        attempt: int,
        attempt_dir: Path,
        answers: Mapping[str, str],
    ) -> None:
        self._engine, self._ctl, self._run = engine, ctl, run
        self._station, self._attempt, self._dir = station, attempt, attempt_dir
        self._answers = dict(answers)
        self._lock = threading.Lock()
        self.added: list[Artifact] = []
        self.route: Route | None = None

    @property
    def run(self) -> Run:
        return self._run

    @property
    def attempt(self) -> int:
        return self._attempt

    @property
    def attempt_dir(self) -> Path:
        return self._dir

    @property
    def answers(self) -> Mapping[str, str]:
        return dict(self._answers)

    @property
    def cancel_requested(self) -> bool:
        """True once the run is being cancelled; a long station should stop soon (its result
        is discarded anyway). Not part of ``StationContext``: read it with ``getattr``."""
        return self._ctl.cancel.is_set()

    def artifacts(
        self, kind: ArtifactKind | None = None, station: StationId | None = None
    ) -> tuple[Artifact, ...]:
        manifest = self._engine._store.get_artifacts(self._run.id)
        out: list[Artifact] = []
        for state in self._run.stations[: STATION_ORDER.index(self._station)]:
            if station is not None and state.id is not station:
                continue
            for attempt in state.attempts:
                if not attempt.current:
                    continue
                for artifact_id in attempt.artifact_ids:
                    art = manifest[artifact_id]
                    if kind is None or art.kind is kind:
                        out.append(art)
        return tuple(out)

    def submission(self, work_id: str) -> Artifact | None:
        """Latest SUBMISSION the AI handed in for this station's ``work_id`` (R12)."""
        return self._engine._store.latest_submission(self._run.id, self._station, work_id)

    def inputs(self) -> tuple[Artifact, ...]:
        """User inputs (registered by the daemon with ``meta["input"]``), oldest first."""
        manifest = self._engine._store.get_artifacts(self._run.id)
        return tuple(
            a for a in manifest.values() if a.kind in _INPUT_KINDS and a.meta.get("input") is True
        )

    def artifact_path(self, artifact: Artifact) -> Path:
        return self._engine._store.artifact_path(self._run.id, artifact)

    def add_artifact(
        self, path: Path, kind: ArtifactKind, meta: Mapping[str, Any] | None = None
    ) -> Artifact:
        base = self._dir.resolve()
        p = Path(path)
        resolved = (p if p.is_absolute() else base / p).resolve()
        if not resolved.is_relative_to(base):
            raise UnsafePathError(f"{str(path)!r} is outside the attempt directory")
        art = self._engine._store.register_artifact(
            self._run.id, resolved, kind, self._station, self._attempt, meta
        )
        with self._lock:
            self.added.append(art)
        self._engine._emit(
            self._ctl,
            EventType.ARTIFACT_ADDED,
            self._station,
            self._attempt,
            {"artifact": art.model_dump(mode="json")},
        )
        return art

    def progress(self, message: str, fraction: float | None = None) -> None:
        if fraction is not None and not 0.0 <= fraction <= 1.0:
            raise ValueError("fraction must be within 0..1")
        self._engine._emit(
            self._ctl,
            EventType.STATION_PROGRESS,
            self._station,
            self._attempt,
            {"message": message, "fraction": fraction},
        )

    def set_route(self, route: Route) -> None:
        if self._station is not StationId.ROUTE:
            raise LineError("only the ROUTE station may set the route")
        self.route = route


class Engine(LineEngine):
    def __init__(
        self,
        store: ProjectStore,
        stations: Mapping[StationId, Station],
        policy: LinePolicy | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._store = store
        self._stations = dict(stations)
        self._policy = policy or LinePolicy()
        self._clock = clock or (lambda: datetime.now(UTC))
        self._ctls: dict[str, _RunCtl] = {}
        self._ctls_lock = threading.Lock()
        self._sinks: list[EventSink] = []
        self._sinks_lock = threading.Lock()
        for run_id in store.list_run_ids():
            try:
                self._recover(self._ctl(run_id))
            except (StoreError, OSError, ValueError) as exc:
                # One damaged run must not keep the daemon from starting: set it aside.
                with self._ctls_lock:
                    self._ctls.pop(run_id, None)
                if not isinstance(exc, CorruptDataError):
                    exc = CorruptDataError(f"run {run_id} cannot be opened: {exc}")
                store.mark_corrupt("run", run_id, exc)

    # ------------------------------------------------------------------ plumbing

    def _now(self) -> datetime:
        return self._clock()

    def _ctl(self, run_id: str) -> _RunCtl:
        with self._ctls_lock:
            ctl = self._ctls.get(run_id)
            if ctl is None:
                run = self._store.get_run(run_id)
                seq = self._store.recover_log(run_id, run)
                ctl = self._ctls[run_id] = _RunCtl(run=run, seq=seq)
            return ctl

    def _publish(self, events: list[Event]) -> None:
        with self._sinks_lock:
            sinks = list(self._sinks)
        for event in events:
            for sink in sinks:
                try:
                    sink(event)
                except Exception:
                    log.exception("event sink failed for seq %s", event.seq)

    def _make_events(self, ctl: _RunCtl, specs: list[_Ev], revision: int | None) -> list[Event]:
        events: list[Event] = []
        seq = ctl.seq
        for type_, station, attempt, payload in specs:
            seq += 1
            body = dict(payload) if revision is None else {**payload, "revision": revision}
            events.append(
                Event(
                    seq=seq,
                    run_id=ctl.run.id,
                    type=type_,
                    at=self._now(),
                    station=station,
                    attempt=attempt,
                    payload=body,
                )
            )
        return events

    def _rollback_log(self, ctl: _RunCtl, keep_seq: int) -> None:
        """Cut the log back to ``keep_seq`` after a failed write. If even that fails the cached
        state can no longer be trusted: forget it, the next call reloads (and repairs) from disk."""
        try:
            self._store.truncate_events_after(ctl.run.id, keep_seq)
        except Exception:
            log.exception(
                "run %s: could not roll the event log back; reloading from disk", ctl.run.id
            )
            with self._ctls_lock:
                self._ctls.pop(ctl.run.id, None)

    def _emit(
        self,
        ctl: _RunCtl,
        type_: EventType,
        station: StationId | None,
        attempt: int | None,
        payload: dict[str, Any],
    ) -> None:
        """Append an event that is not a state change (no revision bump)."""
        with ctl.seq_lock:
            events = self._make_events(ctl, [(type_, station, attempt, payload)], None)
            try:
                self._store.append_events(ctl.run.id, events)
            except Exception:
                self._rollback_log(ctl, ctl.seq)
                raise
            ctl.seq = events[-1].seq
            self._publish(events)

    def _persisted(self, run: Run) -> bool:
        """Is ``run`` what run.json holds right now? (The truth after an ambiguous save.)"""
        try:
            return self._store.get_run(run.id) == run
        except Exception:  # noqa: BLE001 - "cannot tell" counts as "not persisted"
            return False

    def _commit(
        self, ctl: _RunCtl, new_run: Run, specs: list[_Ev], reason: str | None = None
    ) -> Run:
        """One state change: log events, persist the run, then publish (R8).

        run.json is the commit point; see the module docstring for what a failure leaves.
        """
        with ctl.seq_lock:
            old = ctl.run
            specs = list(specs)
            if new_run.status is not old.status:
                payload: dict[str, Any] = {
                    "status": new_run.status.value,
                    "previous": old.status.value,
                }
                if reason:
                    payload["reason"] = reason
                specs.append((EventType.RUN_STATUS, None, None, payload))
            revision = old.revision + 1
            events = self._make_events(ctl, specs, revision)
            final = new_run.model_copy(
                update={"revision": revision, "last_event_seq": events[-1].seq}
            )
            try:
                self._store.append_events(old.id, events)
                try:
                    self._store.save_run(final)
                except Exception:
                    if not self._persisted(final):
                        raise
                    log.warning(
                        "run %s: saving run.json reported an error but it was written",
                        old.id,
                        exc_info=True,
                    )
            except Exception:
                self._rollback_log(ctl, ctl.seq)
                raise
            ctl.seq = events[-1].seq
            ctl.run = final
            self._publish(events)
            return final

    @staticmethod
    def _with_station(run: Run, state: StationState, **update: Any) -> Run:
        idx = STATION_ORDER.index(state.id)
        stations = list(run.stations)
        stations[idx] = state
        return run.model_copy(update={"stations": tuple(stations), **update})

    # ------------------------------------------------------------------ recovery

    def _recover(self, ctl: _RunCtl) -> None:
        """Crash recovery: an attempt left RUNNING was interrupted (halts the run)."""
        with ctl.lock:
            run = ctl.run
            running = [s for s in run.stations if s.status is StationStatus.RUNNING]
            if not running and run.status is not RunStatus.RUNNING:
                return
            now = self._now()
            specs: list[_Ev] = []
            new = run
            for state in running:
                last = state.attempts[-1]
                record = last.model_copy(
                    update={
                        "status": StationStatus.FAILED,
                        "finished_at": now,
                        "error": "interrupted",
                    }
                )
                fixed = state.model_copy(
                    update={
                        "status": StationStatus.FAILED,
                        "attempts": (*state.attempts[:-1], record),
                    }
                )
                new = self._with_station(new, fixed)
                specs.append(
                    (
                        EventType.STATION_FINISHED,
                        state.id,
                        record.attempt,
                        {"status": "failed", "error": "interrupted", "gate_passed": None},
                    )
                )
            if new.status is not RunStatus.CANCELLED:
                new = new.model_copy(update={"status": RunStatus.HALTED})
            self._commit(ctl, new, specs, reason="interrupted")

    # ------------------------------------------------------------------ public API

    def create_run(self, project_id: str) -> Run:
        now = self._now()
        run = self._store.create_run(project_id, created_at=now)
        ctl = self._ctl(run.id)
        with ctl.lock:
            return self._commit(
                ctl, run, [(EventType.RUN_CREATED, None, None, {"project_id": project_id})]
            )

    def get(self, run_id: str) -> Run:
        return self._ctl(run_id).run

    def events(self, run_id: str, after_seq: int = 0) -> tuple[Event, ...]:
        return tuple(self.iter_events(run_id, after_seq))

    def iter_events(self, run_id: str, after_seq: int = 0) -> Iterator[Event]:
        """Stream the persisted events after ``after_seq`` without loading the log.

        Only events of commits that took effect are served (``seq`` up to the run's current
        position), never ones that are being written or are about to be rolled back.
        """
        ctl = self._ctl(run_id)
        return self._store.iter_events(run_id, after_seq, up_to=ctl.seq)

    def subscribe(self, sink: EventSink) -> Callable[[], None]:
        with self._sinks_lock:
            self._sinks.append(sink)

        def unsubscribe() -> None:
            with self._sinks_lock:
                if sink in self._sinks:
                    self._sinks.remove(sink)

        return unsubscribe

    def advance(self, run_id: str) -> Run:
        ctl = self._ctl(run_id)
        return self._op(ctl, lambda: self._advance_locked(ctl))

    def retry(self, run_id: str, station: StationId | None = None) -> Run:
        ctl = self._ctl(run_id)

        def op() -> Run:
            run = self._require_not_cancelled(ctl)
            target = station if station is not None else run.halted_at
            if target is None:
                raise InvalidOperation("run is not halted at any station; pass a station")
            return self._restart_locked(ctl, target, "retry")

        return self._op(ctl, op)

    def rerun_from(self, run_id: str, station: StationId) -> Run:
        ctl = self._ctl(run_id)

        def op() -> Run:
            self._require_not_cancelled(ctl)
            return self._restart_locked(ctl, station, "rerun_from")

        return self._op(ctl, op)

    def answer(self, run_id: str, answers: Mapping[str, str]) -> Run:
        ctl = self._ctl(run_id)
        return self._op(ctl, lambda: self._answer_locked(ctl, run_id, answers))

    def _answer_locked(self, ctl: _RunCtl, run_id: str, answers: Mapping[str, str]) -> Run:
        run = self._require_not_cancelled(ctl)
        waiting = run.halted_at
        if run.status is not RunStatus.WAITING_USER or waiting is None:
            hint = (
                "; it waits for work from the AI (submit, then advance)"
                if run.status is RunStatus.WAITING_AGENT
                else ""
            )
            raise InvalidOperation(f"run is not waiting for answers{hint}")
        if not answers:
            raise InvalidOperation("no answers given")
        latest = run.station(waiting).latest
        asked = {q.id for q in (latest.questions if latest else ())}
        unknown = sorted(set(answers) - asked)
        if unknown:
            raise InvalidOperation(f"unknown question ids: {unknown}")
        self._check_rerunnable(run, waiting)  # R10: validate before storing anything
        self._store.merge_answers(run_id, answers)
        return self._restart_locked(ctl, waiting, "answer", answered=sorted(answers))

    def submit(self, run_id: str, station: StationId, work_id: str, content: str) -> Run:
        return self.submit_work(run_id, station, work_id, content)[0]

    def submit_work(
        self, run_id: str, station: StationId, work_id: str, content: str
    ) -> tuple[Run, Artifact]:
        """R12: store AI-supplied work as the next version of ``(station, work_id)``.

        Takes only the sequence lock, never the run lock: a submission must be refused at once
        (not wait) while a station is running, and no commit can start a station while it holds
        the lock. It changes no station, but it is a commit (revision + 1, one
        ``submission_added`` event) so that clients notice that the inputs of the line changed.
        """
        if not isinstance(work_id, str) or not _WORK_ID_RE.fullmatch(work_id):
            raise InvalidSubmission(
                f"invalid work_id {work_id!r}: use lowercase letters, digits and _, "
                "starting with a letter (e.g. 'brief')"
            )
        if not isinstance(content, str) or not content.strip():
            raise InvalidSubmission("content must not be empty")
        try:
            size = len(content.encode("utf-8"))
        except UnicodeEncodeError:
            raise InvalidSubmission("content must be valid UTF-8 text") from None
        if size > SUBMISSION_MAX_BYTES:
            raise InvalidSubmission(
                f"content is {size} bytes; the limit is {SUBMISSION_MAX_BYTES} (1 MiB)"
            )
        ctl = self._ctl(run_id)
        with ctl.seq_lock:
            run = ctl.run
            if run.status in _NO_SUBMIT:
                raise InvalidOperation(
                    f"run is {run.status.value}; a submission is accepted while the run is "
                    "idle, halted, waiting_user or waiting_agent"
                )
            attempts = len(run.station(station).attempts)
            art = self._store.add_submission(run_id, station, work_id, content, max(1, attempts))
            new = self._commit(
                ctl,
                run,
                [
                    (
                        EventType.SUBMISSION_ADDED,
                        station,
                        None,
                        {
                            "artifact": art.model_dump(mode="json"),
                            "work_id": work_id,
                            "version": art.meta["version"],
                        },
                    )
                ],
            )
            return new, art

    def waive(self, run_id: str, station: StationId, check_ids: Sequence[str], reason: str) -> Run:
        ctl = self._ctl(run_id)
        return self._op(ctl, lambda: self._waive_locked(ctl, station, check_ids, reason))

    def cancel(self, run_id: str) -> Run:
        """Cancel the run and return at once, whatever is running.

        An idle run is cancelled on the spot. If an operation holds the run lock (a station is
        running), the request is recorded and the station is told through
        ``ctx.cancel_requested``; the operation applies the cancel as soon as the station
        returns, discarding its result. The returned run is then still ``running``; see
        ``cancelling``.
        """
        ctl = self._ctl(run_id)
        with ctl.cancel_gate:
            if ctl.run.status in _TERMINAL:
                return ctl.run
            ctl.cancel.set()
            if ctl.lock.acquire(blocking=False):
                try:
                    return self._apply_cancel(ctl)
                finally:
                    ctl.lock.release()
        running = [s for s in ctl.run.stations if s.status is StationStatus.RUNNING]
        station = running[0] if running else None
        self._emit(
            ctl,
            EventType.STATION_PROGRESS,
            station.id if station else None,
            len(station.attempts) if station else None,
            {"message": "cancel requested", "fraction": None, "cancel_requested": True},
        )
        return ctl.run

    def cancelling(self, run_id: str) -> bool:
        """A cancel was requested and the running station has not returned yet."""
        ctl = self._ctl(run_id)
        return ctl.cancel.is_set() and ctl.run.status not in _TERMINAL

    # ------------------------------------------------------------------ operations

    def _op(self, ctl: _RunCtl, fn: Callable[[], Run]) -> Run:
        """Run ``fn`` under the run lock; finish a cancel requested meanwhile before letting go.

        Checking the flag and releasing the lock happen under ``cancel_gate``, which
        ``cancel`` also holds while it sets the flag and tries the lock: so a cancel is always
        applied by exactly one side, never lost between "last check" and "unlock".
        """
        ctl.lock.acquire()
        result: Run | None = None
        failure: BaseException | None = None
        try:
            self._heal(ctl)
            result = fn()
        except BaseException as exc:  # noqa: BLE001 - re-raised below, after the cancel check
            failure = exc
        with ctl.cancel_gate:
            try:
                if ctl.cancel.is_set():
                    cancelled = self._apply_cancel(ctl)
                    result = result if failure is not None else cancelled
            finally:
                ctl.lock.release()
        if failure is not None:
            raise failure
        assert result is not None
        return result

    def _apply_cancel(self, ctl: _RunCtl) -> Run:
        """With the run lock held: turn a pending cancel request into CANCELLED."""
        self._heal(ctl)
        try:
            return self._cancel_locked(ctl)
        finally:
            ctl.cancel.clear()

    def _heal(self, ctl: _RunCtl) -> None:
        """With the run lock held no station can be running, so a RUNNING one is a leftover of
        a commit that failed while the station finished: mark it interrupted (like a restart)."""
        if any(s.status is StationStatus.RUNNING for s in ctl.run.stations):
            self._recover(ctl)

    def _require_not_cancelled(self, ctl: _RunCtl) -> Run:
        if ctl.run.status is RunStatus.CANCELLED:
            raise InvalidOperation("run is cancelled")
        return ctl.run

    def _cancel_locked(self, ctl: _RunCtl) -> Run:
        run = ctl.run
        if run.status in _TERMINAL:
            return run
        return self._commit(
            ctl, run.model_copy(update={"status": RunStatus.CANCELLED}), [], reason="cancelled"
        )

    @staticmethod
    def _blocking(run: Run) -> StationState | None:
        return next((s for s in run.stations if s.status not in ADVANCING), None)

    def _waive_locked(
        self, ctl: _RunCtl, station: StationId, check_ids: Sequence[str], reason: str
    ) -> Run:
        """R11. Everything is validated before anything is written."""
        run = ctl.run
        if run.status is not RunStatus.HALTED:
            raise InvalidOperation(f"run is {run.status.value}, not halted at a failed gate")
        if run.halted_at is not station:
            where = run.halted_at.value if run.halted_at else "no station"
            raise InvalidOperation(f"run is halted at {where}, not at {station.value}")
        record = run.station(station).latest
        if record is None or record.status is not StationStatus.FAILED or not record.current:
            raise InvalidOperation(f"{station.value} has no failed attempt to waive")
        if record.error is not None or record.gate is None:
            raise InvalidOperation(
                f"{station.value} stopped on an error, not a failed gate; only retry can help"
            )

        reason = reason.strip()
        if len(reason) < _MIN_REASON_CHARS:
            raise InvalidWaiver(f"reason needs at least {_MIN_REASON_CHARS} characters")
        ids = list(dict.fromkeys(check_ids))
        if not ids:
            raise InvalidWaiver("no check ids given")
        gate = record.gate
        by_id = {c.id: c for c in gate.checks}
        blocking = {c.id for c in gate.blocking}
        already = {w.check_id for w in record.waivers}
        for cid in ids:
            if cid not in by_id:
                raise InvalidWaiver(f"unknown check {cid!r}")
            if cid not in blocking:
                raise InvalidWaiver(f"check {cid!r} is not blocking")
            if not by_id[cid].waivable:
                raise InvalidWaiver(f"check {cid!r} cannot be waived")
            if cid in already:
                raise InvalidWaiver(f"check {cid!r} is already waived")

        now = self._now()
        waivers = (*record.waivers, *(Waiver(check_id=c, reason=reason, at=now) for c in ids))
        remaining = sorted(blocking - {w.check_id for w in waivers})
        status = StationStatus.PASSED_WAIVED if not remaining else StationStatus.FAILED
        new_record = record.model_copy(update={"waivers": waivers, "status": status})
        state = run.station(station)
        new_state = state.model_copy(
            update={
                "status": status,
                "attempts": (*state.attempts[:-1], new_record),
            }
        )
        payload = {
            "check_ids": ids,
            "reason": reason,
            "status": status.value,
            "remaining": remaining,
        }
        if status is StationStatus.PASSED_WAIVED:
            ctl.auto_retries.pop(station, None)
        return self._commit(
            ctl,
            self._with_station(run, new_state),
            [(EventType.STATION_WAIVED, station, record.attempt, payload)],
        )

    def _check_rerunnable(self, run: Run, station: StationId) -> None:
        """Validate a restart from ``station`` (R5, R10) without changing anything."""
        blocking = self._blocking(run)
        idx = STATION_ORDER.index(station)
        if blocking is not None and idx > STATION_ORDER.index(blocking.id):
            raise InvalidOperation(
                f"{station.value} has not run yet; the line stops at {blocking.id.value}"
            )
        self._check_attempts(run, station)

    def _check_attempts(self, run: Run, station: StationId) -> None:
        """R10: no station from ``station`` on may already be at the attempt cap."""
        for state in run.stations[STATION_ORDER.index(station) :]:
            if len(state.attempts) >= self._policy.max_attempts_per_station:
                raise AttemptLimitError(
                    f"{state.id.value} already used {len(state.attempts)} attempts "
                    f"(max {self._policy.max_attempts_per_station})"
                )

    def _restart_locked(self, ctl: _RunCtl, station: StationId, reason: str, **extra: Any) -> Run:
        self._check_rerunnable(ctl.run, station)
        self._invalidate(ctl, station, reason, **extra)
        return self._advance_locked(ctl)

    def _invalidate(
        self,
        ctl: _RunCtl,
        station: StationId,
        reason: str,
        *,
        keep_auto_retries: bool = False,
        **extra: Any,
    ) -> Run:
        """R5/R6: supersede ``station`` and everything after it; they return to PENDING."""
        run = ctl.run
        idx = STATION_ORDER.index(station)
        stations = list(run.stations)
        for i in range(idx, len(stations)):
            state = stations[i]
            attempts = tuple(
                a.model_copy(update={"current": False}) if a.current else a for a in state.attempts
            )
            stations[i] = state.model_copy(
                update={"status": StationStatus.PENDING, "attempts": attempts}
            )
            if not keep_auto_retries:
                ctl.auto_retries.pop(state.id, None)
        route = None if idx <= STATION_ORDER.index(StationId.ROUTE) else run.route
        new = run.model_copy(
            update={"stations": tuple(stations), "status": RunStatus.RUNNING, "route": route}
        )
        payload = {
            "from_station": station.value,
            "reason": reason,
            "stations": [s.value for s in STATION_ORDER[idx:]],
            **extra,
        }
        return self._commit(ctl, new, [(EventType.RUN_INVALIDATED, station, None, payload)])

    def _advance_locked(self, ctl: _RunCtl) -> Run:
        first = self._blocking(ctl.run)
        if first is not None and first.status in (
            StationStatus.PENDING,
            StationStatus.WAITING_AGENT,
        ):
            for sid in STATION_ORDER[STATION_ORDER.index(first.id) :]:
                if sid not in self._stations:
                    raise MissingStationError(f"no implementation registered for {sid.value}")
        if first is not None and first.status is StationStatus.WAITING_AGENT:
            # R12: the waiting station is retried. This is not a failed attempt, so the
            # automatic retry count stays; the attempt cap (R10) applies and is checked first.
            self._check_attempts(ctl.run, first.id)
            self._invalidate(ctl, first.id, "agent_work", keep_auto_retries=True)
        while True:
            if ctl.cancel.is_set():
                return self._cancel_locked(ctl)
            run = ctl.run
            if run.status in _TERMINAL:
                return run
            blocking = self._blocking(run)
            if blocking is None:  # R9
                return self._commit(ctl, run.model_copy(update={"status": RunStatus.COMPLETED}), [])
            if blocking.status in (
                StationStatus.FAILED,
                StationStatus.WAITING_USER,
                StationStatus.WAITING_AGENT,
            ):
                return run  # R2/R3/R12: resting until retry/answer/advance
            if blocking.status is StationStatus.RUNNING:
                raise LineError(f"{blocking.id.value} is RUNNING without a worker")
            self._attempt(ctl, blocking.id)

    # ------------------------------------------------------------------ one attempt

    @staticmethod
    def _error_text(exc: BaseException) -> str:
        return f"{type(exc).__name__}: {exc}"[:_ERROR_LIMIT]

    def _collect_artifacts(
        self, ctl: _RunCtl, ctx: _Context, sid: StationId, attempt: int, outcome: StationOutcome
    ) -> tuple[str, ...]:
        ids = [a.id for a in ctx.added]
        for art in outcome.artifacts:
            if art.id in ids:
                continue
            if art.station is not sid or art.attempt != attempt:
                raise LineError(f"artifact {art.id} does not belong to {sid.value}#{attempt}")
            self._store.adopt_artifact(ctl.run.id, art)
            ids.append(art.id)
        return tuple(ids)

    def _attempt(self, ctl: _RunCtl, sid: StationId) -> None:
        """Start, execute and record one attempt of ``sid`` (two commits)."""
        run = ctl.run
        state = run.station(sid)
        number = len(state.attempts) + 1
        if number > self._policy.max_attempts_per_station:
            raise AttemptLimitError(f"{sid.value} would exceed the attempt cap")
        attempt_dir = self._store.attempt_dir(run.id, sid, number)
        answers = self._store.load_answers(run.id)

        started = AttemptRecord(
            attempt=number, started_at=self._now(), status=StationStatus.RUNNING
        )
        starting = self._with_station(
            run,
            state.model_copy(
                update={"status": StationStatus.RUNNING, "attempts": (*state.attempts, started)}
            ),
            status=RunStatus.RUNNING,
        )
        run = self._commit(ctl, starting, [(EventType.STATION_STARTED, sid, number, {})])

        ctx = _Context(self, ctl, run, sid, number, attempt_dir, answers)
        outcome: StationOutcome | None = None
        error: str | None = None
        artifact_ids: tuple[str, ...] = ()
        try:
            result = self._stations[sid].run(ctx)
            if not isinstance(result, StationOutcome):
                raise TypeError(f"station returned {type(result).__name__}, not StationOutcome")
            artifact_ids = self._collect_artifacts(ctl, ctx, sid, number, result)
            outcome = result
        except Exception as exc:  # noqa: BLE001 - R7: any station failure is evidence
            error = self._error_text(exc)
            artifact_ids = tuple(a.id for a in ctx.added)
            log.warning("station %s attempt %d raised: %s", sid.value, number, error)

        cancelled = ctl.cancel.is_set()
        if cancelled:  # the user gave up on this run: what the station concluded is moot
            outcome, error = None, _CANCELLED
        try:
            self._finish(ctl, ctx, sid, started, outcome, error, artifact_ids, cancelled)
        except Exception:
            # The result could not be saved. Mark the attempt interrupted if possible; if that
            # fails too, the next operation does it (``_heal``).
            try:
                self._recover(ctl)
            except Exception:
                log.exception("run %s: could not mark %s interrupted", ctl.run.id, sid.value)
            raise

    def _finish(
        self,
        ctl: _RunCtl,
        ctx: _Context,
        sid: StationId,
        started: AttemptRecord,
        outcome: StationOutcome | None,
        error: str | None,
        artifact_ids: tuple[str, ...],
        cancelled: bool = False,
    ) -> None:
        run = ctl.run
        state = run.station(sid)
        gate = outcome.gate if outcome else None
        questions: tuple[Question, ...] = outcome.questions if outcome else ()
        work = outcome.work if outcome else ()
        skipped = outcome.skipped_reason if outcome else None

        if error is not None:
            status = StationStatus.FAILED
        elif questions:
            status = StationStatus.WAITING_USER
        elif work:
            status = StationStatus.WAITING_AGENT
        elif skipped is not None:
            status = StationStatus.SKIPPED
        elif gate is not None and gate.passed:
            status = StationStatus.PASSED
        else:
            status = StationStatus.FAILED  # R2

        will_retry = (
            status is StationStatus.FAILED
            and outcome is not None
            and gate is not None
            and outcome.auto_fixable
            and ctl.auto_retries.get(sid, 0) < self._policy.max_auto_retries
            and started.attempt < self._policy.max_attempts_per_station
            and not ctl.cancel.is_set()
        )

        record = started.model_copy(
            update={
                "finished_at": self._now(),
                "status": status,
                "gate": gate,
                "questions": questions,
                "work": work,
                "skipped_reason": skipped,
                "error": error,
                "artifact_ids": artifact_ids,
                "current": not will_retry,
            }
        )
        attempts = (*state.attempts[:-1], record)
        specs: list[_Ev] = [
            (
                EventType.STATION_FINISHED,
                sid,
                record.attempt,
                {
                    "status": status.value,
                    "error": error,
                    "gate_passed": gate.passed if gate is not None else None,
                    "will_retry": will_retry,
                },
            )
        ]

        if will_retry:  # R4: failed attempt stays as evidence; the station is re-attempted
            new_state = state.model_copy(
                update={"status": StationStatus.PENDING, "attempts": attempts}
            )
            new = self._with_station(run, new_state, status=RunStatus.RUNNING)
            specs.append(
                (
                    EventType.RUN_INVALIDATED,
                    sid,
                    None,
                    {
                        "from_station": sid.value,
                        "reason": "auto_retry",
                        "stations": [sid.value],
                    },
                )
            )
        else:
            new_state = state.model_copy(update={"status": status, "attempts": attempts})
            new = self._with_station(run, new_state)
            if status is StationStatus.PASSED and ctx.route is not None:
                new = new.model_copy(update={"route": ctx.route})
            if cancelled:
                run_status = RunStatus.CANCELLED
            elif status is StationStatus.FAILED:
                run_status = RunStatus.HALTED
            elif status is StationStatus.WAITING_USER:
                run_status = RunStatus.WAITING_USER
            elif status is StationStatus.WAITING_AGENT:
                run_status = RunStatus.WAITING_AGENT
            elif all(s.status in ADVANCING for s in new.stations):  # R9
                run_status = RunStatus.COMPLETED
            else:
                run_status = RunStatus.RUNNING
            new = new.model_copy(update={"status": run_status})

        self._commit(ctl, new, specs, reason="cancelled" if cancelled else None)
        if will_retry:
            ctl.auto_retries[sid] = ctl.auto_retries.get(sid, 0) + 1
        elif status is StationStatus.PASSED:
            ctl.auto_retries.pop(sid, None)
