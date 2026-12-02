"""``RunSummary``: the compact view of a run (API.md). Only blocking checks, never passing ones."""

from __future__ import annotations

from typing import Any

from cadai_core.contracts import Run, RunStatus, StationState, StationStatus


def _station_entry(state: StationState) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "id": state.id.value,
        "status": state.status.value,
        "attempts": len(state.attempts),
        # attempts whose gate was evaluated (a waiting turn or a crash has no gate)
        "gate_attempts": sum(1 for a in state.attempts if a.gate is not None),
        "failed_gates": sum(1 for a in state.attempts if a.gate is not None and not a.gate.passed),
    }
    if state.status is StationStatus.PASSED_WAIVED and state.latest is not None:
        entry["waived"] = len(state.latest.waivers)
    return entry


def turn_of(run: Run) -> str:
    """Whose move it is: ``line`` (a station is working), ``agent`` (the AI must act: it has work to
    hand in, a fix to make, or an input to add), ``user`` (a question, a decision or a failed
    check only they may accept) or ``done``. The app uses it to know when to nudge the AI."""
    if run.status in (RunStatus.COMPLETED, RunStatus.CANCELLED):
        return "done"
    if run.status is RunStatus.RUNNING:
        return "line"
    if run.status is RunStatus.WAITING_USER:
        return "user"
    if run.status is RunStatus.HALTED and run.halted_at is not None:
        latest = run.station(run.halted_at).latest
        gate = latest.gate if latest is not None else None
        blocking = gate.blocking if gate is not None else ()
        if blocking and all(c.waivable or c.id == "feedback.stopped" for c in blocking):
            return "user"  # nothing for the AI to fix: the user accepts, or has stopped it
    return "agent"  # idle, waiting_agent, a halt with something to fix, a crash


def since_of(run: Run) -> str:
    """When the run entered its present state: the latest moment any station attempt started or
    ended (a state changes only when an attempt does); a run nothing ran for: its creation."""
    moments = [run.created_at]
    for state in run.stations:
        for a in state.attempts:
            moments.append(a.finished_at or a.started_at)
    return max(moments).isoformat()


def build_summary(run: Run, *, cancelling: bool = False) -> dict[str, Any]:
    """``cancelling``: a cancel was requested and the station in flight has not returned yet."""
    halted_at = run.halted_at
    blocking: dict[str, Any] | None = None
    if (
        run.status in (RunStatus.HALTED, RunStatus.WAITING_USER, RunStatus.WAITING_AGENT)
        and halted_at is not None
    ):
        state = run.station(halted_at)
        attempt = state.latest
        checks: list[dict[str, Any]] = []
        questions: list[dict[str, Any]] = []
        work: list[dict[str, Any]] = []
        error = None
        text = f"{halted_at.value} is {state.status.value}"
        if attempt is not None:
            error = attempt.error
            questions = [q.model_dump(mode="json") for q in attempt.questions]
            work = [w.model_dump(mode="json") for w in attempt.work]
            if attempt.gate is not None:
                text = attempt.gate.summary
                checks = [
                    {
                        "id": c.id,
                        "status": c.status.value,
                        "expected": c.expected,
                        "actual": c.actual,
                        "message": c.message,
                        "fix_hint": c.fix_hint,
                        "fix_station": c.fix_station.value if c.fix_station else None,
                        "waivable": c.waivable,
                    }
                    for c in attempt.gate.blocking
                ]
            elif error is not None:
                text = error
            elif questions:
                text = f"{len(questions)} question(s) need an answer"
            elif work:
                text = f"{len(work)} work item(s) requested from the AI"
        blocking = {
            "station": halted_at.value,
            "attempt": attempt.attempt if attempt else 0,
            "summary": text,
            "checks": checks,
            "questions": questions,
            "work": work,
            "error": error,
        }
    summary: dict[str, Any] = {
        "run_id": run.id,
        "project_id": run.project_id,
        "status": run.status.value,
        "revision": run.revision,
        "route": run.route.value if run.route else None,
        "turn": turn_of(run),
        "since": since_of(run),
        "halted_at": halted_at.value if halted_at else None,
        "stations": [_station_entry(s) for s in run.stations],
        "blocking": blocking,
    }
    if cancelling:
        summary["cancelling"] = True
    return summary


def valid_actions(run: Run) -> str:
    """What the caller may do now; used as the ``hint`` of 409 errors."""
    match run.status:
        case RunStatus.IDLE:
            return "advance (start the line) or rerun"
        case RunStatus.RUNNING:
            return "wait for the run to leave 'running' (GET /summary or the SSE stream), or cancel"
        case RunStatus.HALTED:
            if run.halted_at is None:
                return "advance (resume the line), retry or rerun"
            return f"retry (default station: {run.halted_at.value}), rerun, or cancel"
        case RunStatus.WAITING_USER:
            return "answers (POST /answers with the pending question ids), or cancel"
        case RunStatus.WAITING_AGENT:
            return (
                "submit the requested work (POST /submissions, see blocking.work), then "
                "advance; or cancel"
            )
        case RunStatus.COMPLETED:
            return "rerun from a station to redo work; the run cannot be advanced or retried"
        case RunStatus.CANCELLED:
            return "nothing: a cancelled run is final; create a new run"
    raise AssertionError(run.status)  # pragma: no cover


def waivable_hint(run: Run) -> str:
    """Which checks the user may accept right now; used as the ``hint`` of 400 /waive errors."""
    halted_at = run.halted_at
    attempt = run.station(halted_at).latest if halted_at else None
    if attempt is None or attempt.gate is None:
        return "no failed gate to waive"
    done = {w.check_id for w in attempt.waivers}
    ids = sorted(c.id for c in attempt.gate.blocking if c.waivable and c.id not in done)
    where = halted_at.value if halted_at else "-"
    return (
        f"waivable blocking checks of {where}: {ids}"
        if ids
        else f"nothing at {where} can be waived"
    )


def intake_open(run: Run) -> bool:
    """Inputs may be added while station ``intake`` has not passed (or been skipped)."""
    return run.stations[0].status in (
        StationStatus.PENDING,
        StationStatus.FAILED,
        StationStatus.WAITING_USER,
        StationStatus.WAITING_AGENT,
    )
