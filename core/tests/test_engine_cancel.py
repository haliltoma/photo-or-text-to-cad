"""Finding D: ``cancel`` returns at once; a running station is told and its result is dropped."""

from __future__ import annotations

import random
import threading
import time

import pytest

from cadai_core.contracts import ArtifactKind, EventType, RunStatus, StationId, StationStatus
from cadai_core.line.api import Station, StationContext
from cadai_core.line.engine import Engine, InvalidOperation
from cadai_core.line.fakes import ScriptedStation, build_line, ok
from cadai_core.store import ProjectStore
from tests.conftest import FakeClock

S = StationId


class Cooperative(Station):
    """Runs until told to stop (or released), writes a file first, then reports a pass."""

    id = S.BUILD

    def __init__(self) -> None:
        self.started = threading.Event()
        self.release = threading.Event()
        self.saw_cancel = threading.Event()

    def run(self, ctx: StationContext) -> object:
        path = ctx.attempt_dir / "partial.txt"
        path.write_text("half done")
        ctx.add_artifact(path, ArtifactKind.REPORT)
        self.started.set()
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and not self.release.is_set():
            if getattr(ctx, "cancel_requested", False):
                self.saw_cancel.set()
                break
            time.sleep(0.005)
        return ScriptedStation(S.BUILD, [ok()]).run(ctx)


def rig(store: ProjectStore, clock: FakeClock, station: Station):
    engine = Engine(store, {**build_line(), S.BUILD: station}, clock=clock)
    run_id = engine.create_run(store.create_project("x").id).id
    return engine, run_id


def test_the_running_station_is_told_and_cancel_does_not_wait_for_it(
    store: ProjectStore, clock: FakeClock
) -> None:
    station = Cooperative()
    engine, run_id = rig(store, clock, station)
    seen = []
    engine.subscribe(seen.append)
    advancing = threading.Thread(target=engine.advance, args=(run_id,))
    advancing.start()
    assert station.started.wait(10)
    assert not engine.cancelling(run_id)

    started = time.monotonic()
    pending = engine.cancel(run_id)
    assert time.monotonic() - started < 1.0
    assert pending.status is RunStatus.RUNNING and engine.cancelling(run_id)

    assert station.saw_cancel.wait(10)  # the signal reached the station
    advancing.join(10)
    run = engine.get(run_id)
    assert run.status is RunStatus.CANCELLED and not engine.cancelling(run_id)
    attempt = run.station(S.BUILD).latest
    assert attempt.status is StationStatus.FAILED and attempt.error == "cancelled"
    assert attempt.gate is None and len(attempt.artifact_ids) == 1  # evidence is kept
    assert run.station(S.NUMERIC_VERIFY).status is StationStatus.PENDING
    assert store.get_run(run_id) == run
    requested = [e for e in seen if e.payload.get("cancel_requested")]
    assert len(requested) == 1 and requested[0].station is S.BUILD
    assert requested[0].type is EventType.STATION_PROGRESS
    status_events = [e for e in seen if e.type is EventType.RUN_STATUS]
    assert [e.payload["status"] for e in status_events][-1] == "cancelled"
    assert "halted" not in [e.payload["status"] for e in status_events]  # one step, no flicker


def test_every_operation_refuses_a_cancelled_run_and_cancel_is_idempotent(
    store: ProjectStore, clock: FakeClock
) -> None:
    station = Cooperative()
    engine, run_id = rig(store, clock, station)
    t = threading.Thread(target=engine.advance, args=(run_id,))
    t.start()
    assert station.started.wait(10)
    engine.cancel(run_id)
    engine.cancel(run_id)  # a second request while the first is pending: harmless
    t.join(10)
    final = engine.get(run_id)
    assert engine.cancel(run_id) == final
    assert engine.advance(run_id) == final  # a no-op, as for any run that is over
    for call in (lambda: engine.retry(run_id, S.BUILD),
                 lambda: engine.rerun_from(run_id, S.BUILD)):
        with pytest.raises(InvalidOperation, match="cancelled"):
            call()
    assert engine.get(run_id) == final


def test_cancel_on_a_resting_run_is_immediate_and_final(
    store: ProjectStore, clock: FakeClock
) -> None:
    engine = Engine(store, build_line({S.BUILD: [ok()]}), clock=clock)
    run_id = engine.create_run(store.create_project("x").id).id
    engine.advance(run_id)
    assert engine.cancel(run_id).status is RunStatus.COMPLETED  # nothing to cancel
    idle = engine.create_run(store.create_project("y").id).id
    assert engine.cancel(idle).status is RunStatus.CANCELLED and not engine.cancelling(idle)


def test_a_cancel_racing_the_end_of_an_operation_is_never_lost(
    store: ProjectStore, clock: FakeClock
) -> None:
    """Cancel at random moments of a fast run: it ends cancelled or completed, never stuck."""
    rng = random.Random(7)
    engine = Engine(store, build_line(delay=0.001), clock=clock)
    pid = store.create_project("race").id
    outcomes = set()
    for _ in range(40):
        run_id = engine.create_run(pid).id
        advancing = threading.Thread(target=engine.advance, args=(run_id,))
        advancing.start()
        time.sleep(rng.uniform(0, 0.03))
        engine.cancel(run_id)
        advancing.join(10)
        run = engine.get(run_id)
        assert run.status in (RunStatus.CANCELLED, RunStatus.COMPLETED), run.status
        assert not engine.cancelling(run_id)
        assert all(s.status is not StationStatus.RUNNING for s in run.stations)
        assert store.get_run(run_id) == run
        seqs = [e.seq for e in engine.events(run_id)]
        assert seqs == list(range(1, len(seqs) + 1))
        outcomes.add(run.status)
    assert RunStatus.CANCELLED in outcomes


def test_a_cancel_arriving_when_another_operation_queues_behind_the_running_one(
    store: ProjectStore, clock: FakeClock
) -> None:
    station = Cooperative()
    engine, run_id = rig(store, clock, station)
    first = threading.Thread(target=engine.advance, args=(run_id,))
    first.start()
    assert station.started.wait(10)
    second = threading.Thread(target=lambda: _quiet(lambda: engine.advance(run_id)))
    second.start()  # waits for the run lock behind the first
    engine.cancel(run_id)
    first.join(10)
    second.join(10)
    assert engine.get(run_id).status is RunStatus.CANCELLED


def _quiet(fn) -> None:
    try:
        fn()
    except InvalidOperation:
        pass
