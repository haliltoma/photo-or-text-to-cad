"""Concurrent use of one engine: per-run serialisation."""

from __future__ import annotations

import threading
import time

from cadai_core.contracts import LinePolicy, RunStatus, StationId, StationOutcome, StationStatus
from cadai_core.line.api import Station, StationContext
from cadai_core.line.engine import Engine
from cadai_core.line.fakes import ScriptedStation, build_line, ok
from cadai_core.store import ProjectStore
from tests.conftest import FakeClock

S = StationId


def test_parallel_advance_on_one_run_runs_each_station_once(
    store: ProjectStore, clock: FakeClock
) -> None:
    stations = build_line(delay=0.005)
    engine = Engine(store, stations, clock=clock)
    run_id = engine.create_run(store.create_project("x").id).id
    results: list[RunStatus] = []
    errors: list[BaseException] = []

    def work() -> None:
        try:
            results.append(engine.advance(run_id).status)
        except BaseException as exc:  # noqa: BLE001 - surfaced by the assertion below
            errors.append(exc)

    threads = [threading.Thread(target=work) for _ in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert not errors
    assert results == [RunStatus.COMPLETED] * 12
    assert all(s.call_count == 1 for s in stations.values())
    run = engine.get(run_id)
    assert all(len(s.attempts) == 1 for s in run.stations)
    seqs = [e.seq for e in engine.events(run_id)]
    assert seqs == list(range(1, len(seqs) + 1))


def test_parallel_advance_on_different_runs_is_independent(
    store: ProjectStore, clock: FakeClock
) -> None:
    stations = build_line(delay=0.002)
    engine = Engine(store, stations, clock=clock)
    pid = store.create_project("x").id
    run_ids = [engine.create_run(pid).id for _ in range(4)]
    threads = [threading.Thread(target=engine.advance, args=(rid,)) for rid in run_ids]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert all(engine.get(rid).status is RunStatus.COMPLETED for rid in run_ids)
    assert all(s.call_count == 4 for s in stations.values())


def test_parallel_retry_calls_do_not_double_run_the_station(
    store: ProjectStore, clock: FakeClock
) -> None:
    from cadai_core.line.fakes import fail

    stations = build_line({S.BUILD: [fail(), ok()]}, delay=0.005)
    engine = Engine(store, stations, LinePolicy(max_attempts_per_station=5), clock=clock)
    run_id = engine.create_run(store.create_project("x").id).id
    engine.advance(run_id)
    threads = [threading.Thread(target=lambda: _quiet(engine.retry, run_id)) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert engine.get(run_id).status is RunStatus.COMPLETED
    assert stations[S.BUILD].call_count == 2  # the other retries found nothing to retry


def _quiet(fn, *args) -> None:
    from cadai_core.line.engine import InvalidOperation

    try:
        fn(*args)
    except InvalidOperation:
        pass


class Blocker(Station):
    id = S.BUILD

    def __init__(self) -> None:
        self.started = threading.Event()
        self.release = threading.Event()

    def run(self, ctx: StationContext) -> StationOutcome:
        self.started.set()
        assert self.release.wait(timeout=10)
        return ScriptedStation(S.BUILD, [ok()]).run(ctx)


def test_cancel_during_advance_returns_at_once_and_the_station_result_is_discarded(
    store: ProjectStore, clock: FakeClock
) -> None:
    blocker = Blocker()
    stations = {**build_line(), S.BUILD: blocker}
    engine = Engine(store, stations, clock=clock)
    run_id = engine.create_run(store.create_project("x").id).id
    advancing = threading.Thread(target=engine.advance, args=(run_id,))
    advancing.start()
    assert blocker.started.wait(timeout=10)
    assert engine.get(run_id).station(S.BUILD).status is StationStatus.RUNNING  # get() is lock-free

    started = time.monotonic()
    pending = engine.cancel(run_id)  # the station is still blocked: this must not wait for it
    assert time.monotonic() - started < 1.0
    assert pending.status is RunStatus.RUNNING and engine.cancelling(run_id)

    blocker.release.set()
    advancing.join(timeout=10)
    run = engine.get(run_id)
    assert run.status is RunStatus.CANCELLED and not engine.cancelling(run_id)
    build = run.station(S.BUILD)
    assert build.status is StationStatus.FAILED  # its outcome (a pass) was discarded...
    assert build.latest.error == "cancelled" and build.latest.gate is None
    assert build.latest.finished_at is not None  # ...but the attempt is recorded as evidence
    assert run.station(S.NUMERIC_VERIFY).status is StationStatus.PENDING
    assert store.get_run(run_id) == run
    seqs = [e.seq for e in engine.events(run_id)]
    assert seqs == list(range(1, len(seqs) + 1))
