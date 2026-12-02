"""RunSummary counts: waiting turns are attempts, but only evaluated gates are gate attempts."""

from __future__ import annotations

from datetime import UTC, datetime

from cadai_core.contracts import (
    AttemptRecord,
    Check,
    CheckStatus,
    GateResult,
    Question,
    Run,
    StationId,
    StationState,
    StationStatus,
    WorkKind,
    WorkRequest,
    new_run_stations,
)
from cadai_core.daemon.summary import build_summary

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _gate(ok: bool) -> GateResult:
    check = (
        Check(id="c", label="C", status=CheckStatus.PASSED)
        if ok
        else Check(id="c", label="C", status=CheckStatus.FAILED, message="bad")
    )
    return GateResult(checks=(check,), summary="s")


def _attempt(n: int, status: StationStatus, **kw) -> AttemptRecord:
    return AttemptRecord(attempt=n, started_at=NOW, status=status, **kw)


def _entry(attempts: tuple[AttemptRecord, ...], station: StationId = StationId.BUILD) -> dict:
    stations = tuple(
        StationState(id=s.id, status=attempts[-1].status, attempts=attempts)
        if s.id is station
        else s
        for s in new_run_stations()
    )
    run = Run(id="r1", project_id="p1", created_at=NOW, stations=stations)
    return next(e for e in build_summary(run)["stations"] if e["id"] == station.value)


def test_waiting_turns_are_attempts_but_not_gate_attempts() -> None:
    work = (WorkRequest(id="model_source", kind=WorkKind.MODEL_SOURCE, instructions="x"),)
    ask = (Question(id="q", text="t"),)
    entry = _entry(
        (
            _attempt(1, StationStatus.WAITING_AGENT, work=work),
            _attempt(2, StationStatus.WAITING_USER, questions=ask),
            _attempt(3, StationStatus.FAILED, gate=_gate(False)),
            _attempt(4, StationStatus.PASSED, gate=_gate(True)),
        )
    )
    assert entry["attempts"] == 4
    assert entry["gate_attempts"] == 2 and entry["failed_gates"] == 1


def test_a_crash_without_a_gate_is_neither() -> None:
    entry = _entry((_attempt(1, StationStatus.FAILED, error="boom"),))
    assert entry["attempts"] == 1 and entry["gate_attempts"] == 0 and entry["failed_gates"] == 0


def test_a_pending_station_has_zero_counts() -> None:
    run = Run(id="r1", project_id="p1", created_at=NOW, stations=new_run_stations())
    first = build_summary(run)["stations"][0]
    assert first["attempts"] == 0 and first["gate_attempts"] == 0 and first["failed_gates"] == 0
