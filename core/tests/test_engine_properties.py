"""Property tests: random station scripts and random operation sequences.

After every operation the line's invariants must hold, the run on disk must equal the run
in memory, and the event log must equal the events subscribers saw.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from hypothesis import HealthCheck, event, given, settings
from hypothesis import strategies as st

from cadai_core.contracts import (
    ADVANCING,
    STATION_ORDER,
    ArtifactKind,
    Event,
    EventType,
    LinePolicy,
    Route,
    Run,
    RunStatus,
    StationId,
    StationStatus,
)
from cadai_core.line.engine import AttemptLimitError, Engine, InvalidOperation
from cadai_core.line.fakes import Step, ask, boom, build_line, fail, need, ok, skip, work
from cadai_core.store import ProjectStore
from tests.conftest import FakeClock

N = len(STATION_ORDER)

steps = st.sampled_from(
    [ok(), ok(), ok(), ok(soft_fail=True), ok(artifacts=["a.txt", "b.txt"]),
     ok(route=Route.PARAMETRIC), fail(), fail(auto_fixable=True),
     fail(auto_fixable=True, artifacts=["f.txt"]), fail(not_checked=True), ask("q"),
     skip("n/a"), boom("kaput"), fail(waivable=True), fail(waivable=True, auto_fixable=True),
     fail(checks=[("w1", True), ("w2", True)]), fail(checks=[("w1", True), ("x", False)]),
     fail(checks=[("w1", True)], not_checked=True), fail(waivable=True), fail(waivable=True),
     fail(checks=[("w1", True), ("w2", True)]), work("w"), need("w"), need("w"), need("w", ),
     work("w", "x")]
)
scripts = st.fixed_dictionaries({sid: st.lists(steps, max_size=4) for sid in STATION_ORDER})
stations_st = st.sampled_from(STATION_ORDER)
waive_op = st.tuples(
    st.just("waive"),
    st.tuples(
        st.one_of(st.none(), st.none(), stations_st),  # None: the station the run halted at
        # a list of ids, or a bitmask picking from the blocking checks that really exist
        st.one_of(st.sampled_from([["x"], ["nope"], []]), st.integers(0, 7), st.integers(1, 7)),
        st.sampled_from(["fine by me", "fine by me", "no"]),
    ),
)
submit_op = st.tuples(
    st.just("submit"),
    st.tuples(stations_st, st.sampled_from(["w", "w", "x"]), st.sampled_from(["good", "bad", "v"])),
)
ops = st.one_of(
    st.just(("advance", None)),
    submit_op,
    submit_op,
    st.tuples(st.just("retry"), st.one_of(st.none(), stations_st)),
    st.tuples(st.just("rerun"), stations_st),
    st.tuples(st.just("answer"), st.sampled_from([{"q": "1"}, {"bad": "1"}, {}])),
    waive_op,
    waive_op,
    waive_op,
    st.just(("cancel", None)),
    st.just(("reopen", None)),
)
policies = st.builds(
    LinePolicy,
    max_auto_retries=st.integers(0, 3),
    max_attempts_per_station=st.integers(1, 6),
)


def first_blocking(run: Run) -> int:
    for i, s in enumerate(run.stations):
        if s.status not in ADVANCING:
            return i
    return N


def boundary(op: tuple[str, Any], prev: Run) -> int:
    """Stations before this index must be byte-identical after a successful op."""
    kind, arg = op
    if kind == "advance":
        return first_blocking(prev)
    if kind == "retry":
        target = arg or prev.halted_at
        return STATION_ORDER.index(target) if target else N
    if kind == "rerun":
        return STATION_ORDER.index(arg)
    if kind == "submit":
        return N  # no station may change
    if kind in ("answer", "waive"):
        return STATION_ORDER.index(prev.halted_at) if prev.halted_at else N
    return N


def apply(engine: Engine, run_id: str, op: tuple[str, Any]) -> Run:
    kind, arg = op
    if kind == "advance":
        return engine.advance(run_id)
    if kind == "retry":
        return engine.retry(run_id, arg)
    if kind == "rerun":
        return engine.rerun_from(run_id, arg)
    if kind == "answer":
        return engine.answer(run_id, arg)
    if kind == "waive":
        station, ids, reason = arg
        run = engine.get(run_id)
        station = station or run.halted_at or STATION_ORDER[0]
        if isinstance(ids, int):
            latest = run.station(station).latest
            blocking = [c.id for c in latest.gate.blocking] if latest and latest.gate else []
            ids = [c for i, c in enumerate(blocking) if ids >> i & 1]
        return engine.waive(run_id, station, ids, reason)
    if kind == "submit":
        return engine.submit(run_id, *arg)
    return engine.cancel(run_id)


def check_invariants(run: Run, prev: Run, policy: LinePolicy) -> None:
    statuses = [s.status for s in run.stations]
    assert StationStatus.RUNNING not in statuses
    for i, status in enumerate(statuses):
        if status not in ADVANCING:
            tail = statuses[i + 1 :]
            assert all(t is StationStatus.PENDING for t in tail), (
                f"station {i} is {status} but downstream is {tail}"
            )
            break

    for s in run.stations:
        assert len(s.attempts) <= policy.max_attempts_per_station
        current = [a for a in s.attempts if a.current]
        assert len(current) <= 1
        if current:
            assert current[0] is s.attempts[-1]
        if s.status is StationStatus.PENDING:
            assert not current
        else:
            assert s.latest is not None and s.latest.current
            assert s.latest.status is s.status
        if s.status is StationStatus.PASSED:
            assert s.latest.gate is not None and s.latest.gate.passed
            assert not s.latest.error and not s.latest.gate.blocking
        if s.status is StationStatus.PASSED_WAIVED:
            gate = s.latest.gate
            assert gate is not None and not gate.passed and not s.latest.error
            waived = {w.check_id for w in s.latest.waivers}
            assert {c.id for c in gate.blocking} <= waived
            assert all(c.waivable for c in gate.blocking)
        if s.status is StationStatus.SKIPPED:
            assert s.latest.skipped_reason and s.latest.gate is None
        if s.status is StationStatus.FAILED:
            assert s.latest.error or (s.latest.gate is not None and not s.latest.gate.passed)
            if s.latest.waivers:  # partial acceptance: recorded, but something still blocks
                blocking = {c.id: c for c in s.latest.gate.blocking}
                waived = {w.check_id for w in s.latest.waivers}
                assert waived < set(blocking) and all(blocking[i].waivable for i in waived)
        if s.status is StationStatus.WAITING_USER:
            assert s.latest.questions
        if s.status is StationStatus.WAITING_AGENT:
            assert s.latest.work and not s.latest.questions
            assert s.latest.gate is None and s.latest.error is None
        for a in s.attempts:
            assert a.finished_at is not None and a.status is not StationStatus.RUNNING
            if a.error:
                assert a.gate is None and not a.waivers
            if a.waivers:
                assert a.gate is not None and len({w.check_id for w in a.waivers}) == len(a.waivers)
            if a.status is StationStatus.PASSED_WAIVED:
                assert a.waivers

    all_done = all(x in ADVANCING for x in statuses)
    if run.status is RunStatus.COMPLETED:
        assert all_done
    if all_done:
        assert run.status in (RunStatus.COMPLETED, RunStatus.CANCELLED, RunStatus.HALTED)
        if run.status is RunStatus.HALTED:
            assert StationStatus.PASSED_WAIVED in statuses  # advance would complete it
    if run.status is RunStatus.HALTED and run.halted_at is None:
        # only a fully waived station releases the line without a blocking station
        assert StationStatus.PASSED_WAIVED in statuses
    if run.status is RunStatus.WAITING_USER:
        assert run.station(run.halted_at).status is StationStatus.WAITING_USER
    if run.status is RunStatus.WAITING_AGENT:
        assert run.station(run.halted_at).status is StationStatus.WAITING_AGENT
    waiting = [s for s in run.stations if s.status is StationStatus.WAITING_AGENT]
    assert len(waiting) <= 1
    assert bool(waiting) == (run.status is RunStatus.WAITING_AGENT) or (
        run.status is RunStatus.CANCELLED
    )
    assert run.status is not RunStatus.RUNNING
    if run.status is RunStatus.IDLE:
        assert all(not s.attempts for s in run.stations)

    # evidence is append-only: old attempts only ever lose ``current``
    for old, new in zip(prev.stations, run.stations, strict=True):
        assert len(new.attempts) >= len(old.attempts)
        for a, b in zip(old.attempts, new.attempts, strict=False):
            assert not (b.current and not a.current)
            # the only in-place change evidence may get besides ``current``: waivers appended
            # to the current failed attempt (and the status that follows from them)
            same = b.model_copy(update={"current": a.current, "waivers": a.waivers,
                                        "status": a.status})
            assert same == a
            assert b.waivers[: len(a.waivers)] == a.waivers
            if b.waivers != a.waivers or b.status is not a.status:
                assert a.status is StationStatus.FAILED and a.current
    assert run.revision >= prev.revision
    if run != prev:
        assert run.revision > prev.revision


def check_submissions(
    store: ProjectStore, run: Run, expected: dict[tuple[StationId, str], list[str]]
) -> None:
    """Submissions are append-only: every version ever handed in is still there and readable,
    whatever happened to the stations since (reruns, cancel, restarts)."""
    found: dict[tuple[StationId, str], dict[int, str]] = {}
    for art in store.get_artifacts(run.id).values():
        if art.kind is ArtifactKind.SUBMISSION:
            key = (art.station, art.meta["work_id"])
            found.setdefault(key, {})[art.meta["version"]] = (
                store.artifact_path(run.id, art).read_text()
            )
    assert {k: [v[i] for i in sorted(v)] for k, v in found.items()} == expected
    for versions in found.values():
        assert sorted(versions) == list(range(1, len(versions) + 1))
    for (station, work_id), contents in expected.items():
        latest = store.latest_submission(run.id, station, work_id)
        assert latest is not None and store.artifact_path(run.id, latest).read_text() == contents[-1]


def check_persistence(
    engine: Engine, store: ProjectStore, run: Run, captured: list[Event]
) -> None:
    assert store.get_run(run.id) == run
    on_disk = engine.events(run.id)
    assert list(on_disk) == captured
    assert [e.seq for e in on_disk] == list(range(1, len(on_disk) + 1))
    assert run.last_event_seq == on_disk[-1].seq
    manifest = store.get_artifacts(run.id)
    for s in run.stations:
        for a in s.attempts:
            assert all(i in manifest for i in a.artifact_ids)
    raw = (store.run_dir(run.id) / "events.jsonl").read_text().splitlines()
    assert len(raw) == len(on_disk)


def run_property(
    script: dict[StationId, list[Step]], policy: LinePolicy, operations: list[tuple[str, Any]]
) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root, clock = Path(tmp) / "data", FakeClock()
        stations = build_line(script)
        store = ProjectStore(root, clock=clock)
        engine = Engine(store, stations, policy, clock=clock)
        captured: list[Event] = []
        engine.subscribe(captured.append)
        run = engine.create_run(store.create_project("p").id)
        run_id = run.id
        expected: dict[tuple[StationId, str], list[str]] = {}

        for op in [("advance", None), *operations]:
            prev = engine.get(run_id)
            n_events = len(captured)
            kind = op[0]
            if kind == "reopen":
                store = ProjectStore(root, clock=clock)
                engine = Engine(store, stations, policy, clock=clock)
                engine.subscribe(captured.append)
                assert engine.get(run_id) == prev
                run = prev
            else:
                bound = boundary(op, prev)
                try:
                    run = apply(engine, run_id, op)
                except (InvalidOperation, AttemptLimitError):
                    run = engine.get(run_id)
                    assert run == prev and len(captured) == n_events  # R10 / invalid: no change
                    assert store.get_run(run_id) == prev
                else:
                    if kind == "submit":
                        station, work_id, content = op[1]
                        expected.setdefault((station, work_id), []).append(content)
                        assert prev.status not in (RunStatus.COMPLETED, RunStatus.CANCELLED)
                        assert run.stations == prev.stations and run.status is prev.status
                        assert run.revision == prev.revision + 1
                        assert [e.type for e in captured[n_events:]] == [
                            EventType.SUBMISSION_ADDED]
                    if kind == "waive":
                        event(f"waive accepted -> {run.station(prev.halted_at).status.value}")
                    for i in range(bound):
                        assert (run.stations[i].model_dump_json()
                                == prev.stations[i].model_dump_json())
            assert run == engine.get(run_id)
            event(f"{kind} -> run {run.status.value}")
            check_invariants(run, prev, policy)
            check_persistence(engine, store, run, captured)
            check_submissions(store, run, expected)


@settings(max_examples=120, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(script=scripts, policy=policies, operations=st.lists(ops, min_size=1, max_size=20))
def test_line_invariants_hold_under_random_scripts_and_operations(
    script: dict[StationId, list[Step]], policy: LinePolicy, operations: list[tuple[str, Any]]
) -> None:
    run_property(script, policy, operations)


waivable_steps = st.sampled_from(
    [ok(), ok(), fail(waivable=True), fail(waivable=True, auto_fixable=True),
     fail(checks=[("w1", True), ("w2", True)]), fail(checks=[("w1", True), ("x", False)]),
     fail(checks=[("w1", True), ("w2", True), ("w3", True)], not_checked=True), fail(), boom()]
)
waiver_ops = st.one_of(
    waive_op, waive_op, waive_op, st.just(("advance", None)),
    st.tuples(st.just("retry"), st.one_of(st.none(), stations_st)),
    st.tuples(st.just("rerun"), stations_st), st.just(("reopen", None)),
)


@settings(max_examples=120, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    script=st.fixed_dictionaries({sid: st.lists(waivable_steps, max_size=4)
                                  for sid in STATION_ORDER}),
    policy=policies,
    operations=st.lists(waiver_ops, min_size=4, max_size=25),
)
def test_line_invariants_hold_when_waivers_are_in_play(
    script: dict[StationId, list[Step]], policy: LinePolicy, operations: list[tuple[str, Any]]
) -> None:
    """Same invariants, with a mix that actually reaches PASSED_WAIVED and partial waivers."""
    run_property(script, policy, operations)
