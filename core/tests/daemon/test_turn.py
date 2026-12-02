"""``turn`` (whose move) and ``since`` (when the state began) of the run summary."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from cadai_core.contracts import (
    AttemptRecord,
    Check,
    CheckStatus,
    GateResult,
    Question,
    Run,
    RunStatus,
    StationId,
    StationState,
    StationStatus,
    WorkKind,
    WorkRequest,
    new_run_stations,
)
from cadai_core.daemon.summary import build_summary

T0 = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)


def run_with(
    status: RunStatus,
    station: StationId | None = None,
    st: StationStatus = StationStatus.PENDING,
    **attempt: object,
) -> Run:
    stations = list(new_run_stations())
    if station is not None:
        rec = AttemptRecord(
            attempt=1,
            started_at=T0 + timedelta(minutes=1),
            finished_at=T0 + timedelta(minutes=2),
            status=st,
            **attempt,  # type: ignore[arg-type]
        )
        i = [s.id for s in stations].index(station)
        stations[i] = StationState(id=station, status=st, attempts=(rec,))
    return Run(
        id="r_" + "0" * 24,
        project_id="p_" + "0" * 24,
        created_at=T0,
        status=status,
        stations=tuple(stations),
    )


def gate(*checks: Check) -> GateResult:
    return GateResult(checks=checks, summary="s")


def failed(cid: str, **kw: object) -> Check:
    return Check(id=cid, label=cid, status=CheckStatus.FAILED, message="m", **kw)  # type: ignore[arg-type]


CASES = [
    ("idle: the AI adds the input and advances", run_with(RunStatus.IDLE), "agent"),
    (
        "a station is working",
        run_with(RunStatus.RUNNING, StationId.BUILD, StationStatus.RUNNING),
        "line",
    ),
    (
        "the AI owes work",
        run_with(
            RunStatus.WAITING_AGENT,
            StationId.BUILD,
            StationStatus.WAITING_AGENT,
            work=(WorkRequest(id="w", kind=WorkKind.OTHER, instructions="x"),),
        ),
        "agent",
    ),
    (
        "a question for the user",
        run_with(
            RunStatus.WAITING_USER,
            StationId.ANALYSIS,
            StationStatus.WAITING_USER,
            questions=(Question(id="q", text="?"),),
        ),
        "user",
    ),
    (
        "halted: something to fix",
        run_with(
            RunStatus.HALTED,
            StationId.NUMERIC_VERIFY,
            StationStatus.FAILED,
            gate=gate(failed("hole.1", fix_station=StationId.BUILD)),
        ),
        "agent",
    ),
    (
        "halted: only the user may accept it",
        run_with(
            RunStatus.HALTED,
            StationId.VISUAL_VERIFY,
            StationStatus.FAILED,
            gate=gate(failed("finish", waivable=True)),
        ),
        "user",
    ),
    (
        "halted: a mix needs the AI first",
        run_with(
            RunStatus.HALTED,
            StationId.VISUAL_VERIFY,
            StationStatus.FAILED,
            gate=gate(failed("finish", waivable=True), failed("hole.1")),
        ),
        "agent",
    ),
    (
        "halted: the user stopped it at feedback",
        run_with(
            RunStatus.HALTED,
            StationId.FEEDBACK,
            StationStatus.FAILED,
            gate=gate(failed("feedback.stopped")),
        ),
        "user",
    ),
    (
        "halted: accepted suggestions need a rerun",
        run_with(
            RunStatus.HALTED,
            StationId.FEEDBACK,
            StationStatus.FAILED,
            gate=gate(failed("feedback.rerun", fix_station=StationId.SLICE)),
        ),
        "agent",
    ),
    (
        "halted by a crash",
        run_with(RunStatus.HALTED, StationId.BUILD, StationStatus.FAILED, error="boom"),
        "agent",
    ),
    ("completed", run_with(RunStatus.COMPLETED, StationId.DELIVER, StationStatus.PASSED), "done"),
    ("cancelled", run_with(RunStatus.CANCELLED), "done"),
]


@pytest.mark.parametrize(("label", "run", "turn"), CASES, ids=[c[0] for c in CASES])
def test_the_turn_is_whose_move_it_is(label: str, run: Run, turn: str) -> None:
    assert build_summary(run)["turn"] == turn


def test_since_is_when_the_state_began() -> None:
    fresh = build_summary(run_with(RunStatus.IDLE))
    assert fresh["since"] == T0.isoformat()
    waiting = build_summary(
        run_with(
            RunStatus.WAITING_USER,
            StationId.ANALYSIS,
            StationStatus.WAITING_USER,
            questions=(Question(id="q", text="?"),),
        )
    )
    assert waiting["since"] == (T0 + timedelta(minutes=2)).isoformat()


def test_the_http_summary_carries_both_fields(rig) -> None:  # type: ignore[no-untyped-def]
    rid = rig.new_run()
    s = rig.client.get(f"/v1/runs/{rid}/summary").json()
    assert s["turn"] == "agent" and s["since"]
    rig.client.post(f"/v1/runs/{rid}/advance")
    done = rig.wait(rid)
    s = rig.client.get(f"/v1/runs/{rid}/summary").json()
    assert done["status"] == "completed" and s["turn"] == "done"
    other = rig.new_run()
    rig.client.post(f"/v1/runs/{other}/cancel")
    assert rig.client.get(f"/v1/runs/{other}/summary").json()["turn"] == "done"
