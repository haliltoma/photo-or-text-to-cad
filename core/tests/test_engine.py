"""Engine rules R1-R10, recovery, answers, cancel, events."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

from cadai_core.contracts import (
    STATION_ORDER,
    ArtifactKind,
    Event,
    EventType,
    LinePolicy,
    Route,
    Run,
    RunStatus,
    StationId,
    StationOutcome,
    StationStatus,
)
from cadai_core.line.api import Station, StationContext
from cadai_core.line.engine import (
    AttemptLimitError,
    Engine,
    InvalidOperation,
    MissingStationError,
)
from cadai_core.line.fakes import Step, ask, boom, build_line, fail, ok, skip
from cadai_core.store import NotFoundError, ProjectStore
from tests.conftest import FakeClock

S = StationId


class Harness:
    def __init__(
        self,
        store: ProjectStore,
        clock: FakeClock,
        scripts: Mapping[StationId, Sequence[Step]] | None = None,
        policy: LinePolicy | None = None,
    ) -> None:
        self.store, self.clock, self.policy = store, clock, policy
        self.log: list[StationId] = []
        self.stations = build_line(scripts, log=self.log)
        self.engine = Engine(store, self.stations, policy, clock=clock)
        self.project_id = store.create_project("demo").id
        self.run_id = self.engine.create_run(self.project_id).id

    def statuses(self, run: Run | None = None) -> dict[StationId, StationStatus]:
        run = run or self.engine.get(self.run_id)
        return {s.id: s.status for s in run.stations}

    def attempts(self, sid: StationId) -> int:
        return len(self.engine.get(self.run_id).station(sid).attempts)


@pytest.fixture
def make(store: ProjectStore, clock: FakeClock):
    def _make(scripts=None, policy=None) -> Harness:
        return Harness(store, clock, scripts, policy)

    return _make


# ---------------------------------------------------------------- creation


def test_create_run_is_idle_with_all_stations_pending(make) -> None:
    h = make()
    run = h.engine.get(h.run_id)
    assert run.status is RunStatus.IDLE
    assert all(s.status is StationStatus.PENDING and not s.attempts for s in run.stations)
    assert [e.type for e in h.engine.events(h.run_id)] == [EventType.RUN_CREATED]
    with pytest.raises(NotFoundError):
        h.engine.get("r_" + "0" * 24)


# ---------------------------------------------------------------- R1 / R9


def test_r1_r9_stations_run_in_order_and_run_completes(make) -> None:
    h = make()
    run = h.engine.advance(h.run_id)
    assert h.log == list(STATION_ORDER)
    assert run.status is RunStatus.COMPLETED
    assert all(s.status is StationStatus.PASSED for s in run.stations)


def test_r9_skipped_stations_still_complete(make) -> None:
    h = make({S.MESH_PREP: [skip("parametric route")], S.VISUAL_VERIFY: [skip()]})
    run = h.engine.advance(h.run_id)
    assert run.status is RunStatus.COMPLETED
    assert run.station(S.MESH_PREP).status is StationStatus.SKIPPED
    assert run.station(S.MESH_PREP).latest.skipped_reason == "parametric route"


def test_r1_downstream_starts_only_after_upstream_advanced(make) -> None:
    h = make({S.ROUTE: [skip()]})
    h.engine.advance(h.run_id)
    assert h.log.index(S.BUILD) == h.log.index(S.ROUTE) + 1


def test_missing_station_raises_before_changing_anything(
    store: ProjectStore, clock: FakeClock
) -> None:
    partial = {k: v for k, v in build_line().items() if k is not S.SLICE}
    engine = Engine(store, partial, clock=clock)
    run = engine.create_run(store.create_project("x").id)
    revision = engine.get(run.id).revision
    with pytest.raises(MissingStationError):
        engine.advance(run.id)
    assert engine.get(run.id).revision == revision


# ---------------------------------------------------------------- R2


def test_r2_failed_gate_fails_station_halts_run_and_blocks_downstream(make) -> None:
    h = make({S.BUILD: [fail()]})
    run = h.engine.advance(h.run_id)
    assert run.status is RunStatus.HALTED
    assert run.halted_at is S.BUILD
    assert run.station(S.BUILD).status is StationStatus.FAILED
    assert run.station(S.BUILD).latest.gate is not None
    assert h.log[-1] is S.BUILD
    assert all(
        run.station(s).status is StationStatus.PENDING
        for s in STATION_ORDER[STATION_ORDER.index(S.BUILD) + 1 :]
    )


def test_r2_required_not_checked_never_counts_as_passed(make) -> None:
    h = make({S.NUMERIC_VERIFY: [fail(not_checked=True)]})
    run = h.engine.advance(h.run_id)
    assert run.station(S.NUMERIC_VERIFY).status is StationStatus.FAILED
    assert run.status is RunStatus.HALTED


def test_r2_optional_failed_check_does_not_block(make) -> None:
    h = make({S.BUILD: [ok(soft_fail=True)]})
    assert h.engine.advance(h.run_id).status is RunStatus.COMPLETED


def test_advance_on_halted_run_is_a_noop(make) -> None:
    h = make({S.BUILD: [fail()]})
    first = h.engine.advance(h.run_id)
    seq = len(h.engine.events(h.run_id))
    second = h.engine.advance(h.run_id)
    assert second == first
    assert len(h.engine.events(h.run_id)) == seq
    assert h.attempts(S.BUILD) == 1


# ---------------------------------------------------------------- R3


def test_r3_questions_make_station_and_run_wait(make) -> None:
    h = make({S.ANALYSIS: [ask("diameter", "material")]})
    run = h.engine.advance(h.run_id)
    assert run.status is RunStatus.WAITING_USER
    assert run.station(S.ANALYSIS).status is StationStatus.WAITING_USER
    assert [q.id for q in run.station(S.ANALYSIS).latest.questions] == ["diameter", "material"]
    assert S.ROUTE not in h.log
    assert h.engine.advance(h.run_id) == run  # still waiting, no-op


# ---------------------------------------------------------------- R4


def test_r4_auto_fixable_failure_is_retried_until_it_passes(make) -> None:
    h = make({S.BUILD: [fail(auto_fixable=True), fail(auto_fixable=True), ok()]})
    run = h.engine.advance(h.run_id)
    assert run.status is RunStatus.COMPLETED
    attempts = run.station(S.BUILD).attempts
    assert [a.status for a in attempts] == [
        StationStatus.FAILED, StationStatus.FAILED, StationStatus.PASSED
    ]
    assert [a.current for a in attempts] == [False, False, True]


def test_r4_auto_retries_are_limited_by_policy(make) -> None:
    h = make({S.BUILD: [fail(auto_fixable=True)]}, LinePolicy(max_auto_retries=2))
    run = h.engine.advance(h.run_id)
    assert h.attempts(S.BUILD) == 3  # first try + 2 automatic re-attempts
    assert run.status is RunStatus.HALTED
    assert run.station(S.BUILD).status is StationStatus.FAILED


def test_r4_zero_auto_retries(make) -> None:
    h = make({S.BUILD: [fail(auto_fixable=True)]}, LinePolicy(max_auto_retries=0))
    h.engine.advance(h.run_id)
    assert h.attempts(S.BUILD) == 1


def test_r4_not_auto_fixable_is_not_retried(make) -> None:
    h = make({S.BUILD: [fail(auto_fixable=False)]})
    h.engine.advance(h.run_id)
    assert h.attempts(S.BUILD) == 1


def test_r4_manual_retry_resets_the_auto_retry_budget(make) -> None:
    h = make({S.BUILD: [fail(auto_fixable=True)]}, LinePolicy(max_auto_retries=2))
    h.engine.advance(h.run_id)
    assert h.attempts(S.BUILD) == 3
    h.engine.retry(h.run_id)
    assert h.attempts(S.BUILD) == 6


def test_r4_budget_resets_after_station_passed_again(make) -> None:
    script = [fail(auto_fixable=True), ok(), fail(auto_fixable=True), fail(auto_fixable=True), ok()]
    h = make({S.BUILD: script}, LinePolicy(max_auto_retries=2))
    h.engine.advance(h.run_id)  # fail, auto-retry, ok
    h.engine.rerun_from(h.run_id, S.BUILD)  # fail, fail (auto), ok
    assert h.engine.get(h.run_id).status is RunStatus.COMPLETED
    assert h.attempts(S.BUILD) == 5


# ---------------------------------------------------------------- R5 / R6


def test_r5_retry_defaults_to_halted_station_and_keeps_upstream_bytes(make) -> None:
    h = make({S.BUILD: [fail(), ok()]}, None)
    before = h.engine.advance(h.run_id)
    run = h.engine.retry(h.run_id)
    assert run.status is RunStatus.COMPLETED
    for sid in STATION_ORDER[: STATION_ORDER.index(S.BUILD)]:
        assert run.station(sid).model_dump_json() == before.station(sid).model_dump_json()
    assert h.stations[S.INTAKE].call_count == 1
    assert h.stations[S.BUILD].call_count == 2


def test_r5_rerun_from_reruns_station_and_everything_after(make) -> None:
    h = make()
    h.engine.advance(h.run_id)
    run = h.engine.rerun_from(h.run_id, S.ROUTE)
    assert run.status is RunStatus.COMPLETED
    idx = STATION_ORDER.index(S.ROUTE)
    for sid in STATION_ORDER[:idx]:
        assert h.attempts(sid) == 1
    for sid in STATION_ORDER[idx:]:
        assert h.attempts(sid) == 2


def test_r6_attempts_are_append_only_and_superseded_ones_not_current(make) -> None:
    h = make({S.BUILD: [fail(), fail()]})
    h.engine.advance(h.run_id)
    first = h.engine.get(h.run_id)
    h.engine.rerun_from(h.run_id, S.ANALYSIS)
    run = h.engine.get(h.run_id)
    for sid in (S.ANALYSIS, S.ROUTE, S.BUILD):
        old, new = first.station(sid).attempts, run.station(sid).attempts
        assert len(new) == len(old) + 1
        assert not any(a.current for a in new[:-1])
        assert [a.model_copy(update={"current": True}) for a in new[: len(old)]] == [
            a.model_copy(update={"current": True}) for a in old
        ]
    assert run.station(S.INTAKE).latest.current is True
    assert run.station(S.BUILD).latest.current is True


def test_r6_downstream_returns_to_pending_and_event_is_emitted(make) -> None:
    h = make({S.ANALYSIS: [ok(), fail()]})
    h.engine.advance(h.run_id)
    h.engine.rerun_from(h.run_id, S.ANALYSIS)
    run = h.engine.get(h.run_id)
    assert run.station(S.ANALYSIS).status is StationStatus.FAILED
    for sid in STATION_ORDER[2:]:
        assert run.station(sid).status is StationStatus.PENDING
        assert not any(a.current for a in run.station(sid).attempts)
    invalidated = [e for e in h.engine.events(h.run_id) if e.type is EventType.RUN_INVALIDATED]
    assert [e.payload["from_station"] for e in invalidated] == ["analysis"]


def test_rerun_from_a_station_that_never_ran_is_rejected(make) -> None:
    h = make({S.BUILD: [fail()]})
    h.engine.advance(h.run_id)
    with pytest.raises(InvalidOperation):
        h.engine.rerun_from(h.run_id, S.SLICE)
    with pytest.raises(InvalidOperation):
        h.engine.retry(h.run_id, S.DELIVER)


def test_retry_without_a_halted_station_is_rejected(make) -> None:
    h = make()
    h.engine.advance(h.run_id)
    with pytest.raises(InvalidOperation):
        h.engine.retry(h.run_id)


def test_route_is_set_by_route_station_and_cleared_on_invalidation(make) -> None:
    h = make({S.ROUTE: [ok(route=Route.PARAMETRIC), ok()], S.BUILD: [fail()]})
    assert h.engine.advance(h.run_id).route is Route.PARAMETRIC
    h.engine.rerun_from(h.run_id, S.ROUTE)  # second ROUTE attempt does not set a route
    assert h.engine.get(h.run_id).route is None


def test_set_route_outside_route_station_is_an_error_attempt(
    store: ProjectStore, clock: FakeClock
) -> None:
    class Sneaky(Station):
        id = S.BUILD

        def run(self, ctx: StationContext) -> StationOutcome:
            ctx.set_route(Route.PARAMETRIC)
            raise AssertionError("unreachable")

    stations = {**build_line(), S.BUILD: Sneaky()}
    engine = Engine(store, stations, clock=clock)
    run = engine.advance(engine.create_run(store.create_project("x").id).id)
    assert run.station(S.BUILD).latest.error is not None
    assert run.route is None


# ---------------------------------------------------------------- R7


def test_r7_exception_is_failed_attempt_with_error_and_never_auto_retried(make) -> None:
    h = make({S.BUILD: [boom("kaput")]}, LinePolicy(max_auto_retries=5))
    run = h.engine.advance(h.run_id)
    attempt = run.station(S.BUILD).latest
    assert run.status is RunStatus.HALTED
    assert attempt.status is StationStatus.FAILED
    assert attempt.gate is None
    assert "kaput" in (attempt.error or "")
    assert h.attempts(S.BUILD) == 1


def test_r7_manual_retry_after_exception_can_succeed(make) -> None:
    h = make({S.BUILD: [boom(), ok()]})
    h.engine.advance(h.run_id)
    assert h.engine.retry(h.run_id).status is RunStatus.COMPLETED


# ---------------------------------------------------------------- R8


def test_r8_revision_and_seq_are_strictly_increasing_and_match_disk(make) -> None:
    h = make({S.BUILD: [fail(auto_fixable=True), ok()]})
    seen: list[Event] = []
    h.engine.subscribe(seen.append)
    revisions = [h.engine.get(h.run_id).revision]
    h.engine.advance(h.run_id)
    revisions.append(h.engine.get(h.run_id).revision)
    events = h.engine.events(h.run_id)
    assert [e.seq for e in events] == list(range(1, len(events) + 1))
    assert [e.seq for e in seen] == [e.seq for e in events[1:]]  # subscribed after creation
    assert revisions == sorted(set(revisions))
    run = h.store.get_run(h.run_id)
    assert run == h.engine.get(h.run_id)
    assert run.last_event_seq == events[-1].seq
    state_revs = [e.payload["revision"] for e in events if "revision" in e.payload]
    assert state_revs == sorted(state_revs)
    assert state_revs[-1] == run.revision


def test_r8_each_state_change_bumps_revision_by_exactly_one(make) -> None:
    h = make()
    h.engine.advance(h.run_id)
    commits = sorted({e.payload["revision"] for e in h.engine.events(h.run_id)
                      if "revision" in e.payload})
    assert commits == list(range(1, h.engine.get(h.run_id).revision + 1))
    # 11 stations: each has a start commit and a finish commit, plus creation
    assert h.engine.get(h.run_id).revision == 1 + 2 * 11


def test_r8_state_is_persisted_before_the_event_is_published(make) -> None:
    h = make({S.BUILD: [fail()]})
    checked: list[int] = []

    def sink(event: Event) -> None:
        if "revision" not in event.payload:
            return  # progress / artifact events do not change run state
        on_disk = h.store.get_run(h.run_id)
        assert on_disk.revision >= event.payload["revision"]
        assert on_disk.last_event_seq >= event.seq
        assert event in h.store.read_events(h.run_id)
        checked.append(event.seq)

    h.engine.subscribe(sink)
    h.engine.advance(h.run_id)
    assert checked


def test_subscribe_unsubscribe_and_failing_sink_does_not_break_engine(make) -> None:
    h = make()
    got: list[Event] = []
    unsubscribe = h.engine.subscribe(got.append)
    h.engine.subscribe(lambda e: 1 / 0)
    h.engine.advance(h.run_id)
    n = len(got)
    assert n > 0
    unsubscribe()
    h.engine.rerun_from(h.run_id, S.DELIVER)
    assert len(got) == n


def test_events_after_seq_replays_the_tail(make) -> None:
    h = make()
    h.engine.advance(h.run_id)
    all_events = h.engine.events(h.run_id)
    assert h.engine.events(h.run_id, after_seq=5) == all_events[5:]
    assert h.engine.events(h.run_id, after_seq=all_events[-1].seq) == ()


def test_clock_is_injected(make, clock: FakeClock) -> None:
    h = make()
    h.engine.advance(h.run_id)
    times = [e.at for e in h.engine.events(h.run_id)]
    assert times == sorted(times)
    run = h.engine.get(h.run_id)
    assert run.station(S.INTAKE).latest.started_at.year == 2026
    assert run.station(S.INTAKE).latest.finished_at > run.station(S.INTAKE).latest.started_at


# ---------------------------------------------------------------- R10


def test_r10_manual_retry_over_the_cap_raises_and_changes_nothing(make) -> None:
    h = make({S.BUILD: [fail()]}, LinePolicy(max_attempts_per_station=2))
    h.engine.advance(h.run_id)
    h.engine.retry(h.run_id)
    assert h.attempts(S.BUILD) == 2
    before = h.engine.get(h.run_id)
    n_events = len(h.engine.events(h.run_id))
    with pytest.raises(AttemptLimitError):
        h.engine.retry(h.run_id)
    with pytest.raises(AttemptLimitError):
        h.engine.rerun_from(h.run_id, S.INTAKE)
    assert h.engine.get(h.run_id) == before
    assert h.store.get_run(h.run_id) == before
    assert len(h.engine.events(h.run_id)) == n_events


def test_r10_answer_over_the_cap_does_not_store_answers(make) -> None:
    h = make({S.ANALYSIS: [ask("q")]}, LinePolicy(max_attempts_per_station=1))
    h.engine.advance(h.run_id)
    with pytest.raises(AttemptLimitError):
        h.engine.answer(h.run_id, {"q": "1"})
    assert h.store.load_answers(h.run_id) == {}


def test_r10_automatic_retries_stop_at_the_cap_and_halt(make) -> None:
    h = make(
        {S.BUILD: [fail(auto_fixable=True)]},
        LinePolicy(max_auto_retries=10, max_attempts_per_station=3),
    )
    run = h.engine.advance(h.run_id)
    assert h.attempts(S.BUILD) == 3
    assert run.status is RunStatus.HALTED


# ---------------------------------------------------------------- answers


class AnswerProbe(Station):
    id = S.ANALYSIS

    def __init__(self) -> None:
        self.seen: list[dict[str, str]] = []

    def run(self, ctx: StationContext) -> StationOutcome:
        from cadai_core.line.fakes import ScriptedStation

        self.seen.append(dict(ctx.answers))
        return ScriptedStation(S.ANALYSIS, [ask("size"), ok()]).run(ctx)


def test_answer_persists_and_retries_the_waiting_station(
    store: ProjectStore, clock: FakeClock
) -> None:
    probe = AnswerProbe()
    engine = Engine(store, {**build_line(), S.ANALYSIS: probe}, clock=clock)
    run_id = engine.create_run(store.create_project("x").id).id
    assert engine.advance(run_id).status is RunStatus.WAITING_USER
    run = engine.answer(run_id, {"size": "40"})
    assert run.status is RunStatus.COMPLETED
    assert probe.seen == [{}, {"size": "40"}]
    assert store.load_answers(run_id) == {"size": "40"}
    attempts = run.station(S.ANALYSIS).attempts
    assert [a.status for a in attempts] == [StationStatus.WAITING_USER, StationStatus.PASSED]


def test_answer_validation(make) -> None:
    h = make({S.ANALYSIS: [ask("size"), ok()]})
    with pytest.raises(InvalidOperation):
        h.engine.answer(h.run_id, {"size": "1"})  # run is not waiting yet
    h.engine.advance(h.run_id)
    before = h.engine.get(h.run_id)
    with pytest.raises(InvalidOperation):
        h.engine.answer(h.run_id, {"nonsense": "1"})
    with pytest.raises(InvalidOperation):
        h.engine.answer(h.run_id, {})
    assert h.engine.get(h.run_id) == before
    assert h.store.load_answers(h.run_id) == {}


# ---------------------------------------------------------------- cancel


def test_cancel_is_terminal(make) -> None:
    h = make()
    run = h.engine.cancel(h.run_id)
    assert run.status is RunStatus.CANCELLED
    assert h.engine.advance(h.run_id).status is RunStatus.CANCELLED
    assert h.log == []
    for call in (
        lambda: h.engine.retry(h.run_id),
        lambda: h.engine.rerun_from(h.run_id, S.INTAKE),
        lambda: h.engine.answer(h.run_id, {"a": "b"}),
    ):
        with pytest.raises(InvalidOperation):
            call()


def test_cancel_a_halted_run_keeps_evidence(make) -> None:
    h = make({S.BUILD: [fail()]})
    before = h.engine.advance(h.run_id)
    run = h.engine.cancel(h.run_id)
    assert run.status is RunStatus.CANCELLED
    assert run.stations == before.stations
    assert h.engine.cancel(h.run_id) == run  # idempotent


def test_cancel_completed_run_is_a_noop(make) -> None:
    h = make()
    done = h.engine.advance(h.run_id)
    assert h.engine.cancel(h.run_id) == done


# ---------------------------------------------------------------- artifacts and context


class Capture(Station):
    def __init__(self, station_id: StationId, name: str | None = None) -> None:
        self.id = station_id
        self.name = name
        self.snapshots: list[tuple[str, ...]] = []
        self.attempt_dirs: list[Path] = []

    def run(self, ctx: StationContext) -> StationOutcome:
        from cadai_core.line.fakes import ok as ok_step

        self.snapshots.append(tuple(a.path for a in ctx.artifacts()))
        self.attempt_dirs.append(ctx.attempt_dir)
        assert ctx.attempt_dir.is_dir() and not any(ctx.attempt_dir.iterdir())
        if self.name:
            p = ctx.attempt_dir / self.name
            p.write_text("data")
            ctx.add_artifact(p, ArtifactKind.CAD_SOURCE, {"k": 1})
        from cadai_core.line.fakes import ScriptedStation

        return ScriptedStation(self.id, [ok_step()]).run(ctx)


def test_context_shows_only_current_upstream_artifacts(
    store: ProjectStore, clock: FakeClock
) -> None:
    intake = Capture(S.INTAKE, "brief.txt")
    build = Capture(S.BUILD)
    engine = Engine(store, {**build_line(), S.INTAKE: intake, S.BUILD: build}, clock=clock)
    run_id = engine.create_run(store.create_project("x").id).id
    run = engine.advance(run_id)
    assert build.snapshots == [("stations/00-intake/attempt-1/brief.txt",)]
    assert intake.snapshots == [()]
    art = store.get_artifacts(run_id)
    assert [a.path for a in art.values()] == ["stations/00-intake/attempt-1/brief.txt"]
    assert run.station(S.INTAKE).latest.artifact_ids == tuple(art)
    assert next(iter(art.values())).meta == {"k": 1}

    engine.rerun_from(run_id, S.INTAKE)  # attempt 2 supersedes attempt 1's artifact
    assert build.snapshots[-1] == ("stations/00-intake/attempt-2/brief.txt",)
    assert len(store.get_artifacts(run_id)) == 2  # evidence stays on disk


def test_artifact_outside_attempt_dir_fails_the_attempt(
    store: ProjectStore, clock: FakeClock, tmp_path: Path
) -> None:
    class Escaper(Station):
        id = S.BUILD

        def run(self, ctx: StationContext) -> StationOutcome:
            other = ctx.attempt_dir.parent / "elsewhere.txt"
            other.write_text("x")
            ctx.add_artifact(other, ArtifactKind.LOG)  # inside run dir but not attempt dir
            raise AssertionError("unreachable")

    engine = Engine(store, {**build_line(), S.BUILD: Escaper()}, clock=clock)
    run = engine.advance(engine.create_run(store.create_project("x").id).id)
    assert "attempt" in (run.station(S.BUILD).latest.error or "")
    assert run.status is RunStatus.HALTED


def test_hand_built_outcome_artifact_with_wrong_hash_fails_the_attempt(
    store: ProjectStore, clock: FakeClock
) -> None:
    class Liar(Station):
        id = S.BUILD

        def run(self, ctx: StationContext) -> StationOutcome:
            from cadai_core.contracts import Artifact

            p = ctx.attempt_dir / "x.txt"
            p.write_text("x")
            rel = p.relative_to(ctx.attempt_dir.parents[2]).as_posix()
            fake = Artifact(id="a_" + "1" * 24, kind=ArtifactKind.LOG, path=rel,
                            sha256="0" * 64, size_bytes=1, station=S.BUILD, attempt=1)
            from cadai_core.line.fakes import ScriptedStation

            outcome = ScriptedStation(S.BUILD, [ok()]).run(ctx)
            return outcome.model_copy(update={"artifacts": (fake,)})

    engine = Engine(store, {**build_line(), S.BUILD: Liar()}, clock=clock)
    run = engine.advance(engine.create_run(store.create_project("x").id).id)
    assert run.station(S.BUILD).status is StationStatus.FAILED
    assert "artifact" in (run.station(S.BUILD).latest.error or "")


def test_artifact_events_and_progress_events(make) -> None:
    h = make({S.INTAKE: [ok(artifacts=["a.txt"])]})
    h.engine.advance(h.run_id)
    types = [e.type for e in h.engine.events(h.run_id)]
    assert EventType.ARTIFACT_ADDED in types
    assert EventType.STATION_PROGRESS in types
    added = next(e for e in h.engine.events(h.run_id) if e.type is EventType.ARTIFACT_ADDED)
    assert added.station is S.INTAKE and added.attempt == 1
    assert added.payload["artifact"]["path"].endswith("attempt-1/a.txt")


def test_artifact_path_escape_is_rejected_inside_station(
    store: ProjectStore, clock: FakeClock, tmp_path: Path
) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("s")

    class Thief(Station):
        id = S.BUILD

        def run(self, ctx: StationContext) -> StationOutcome:
            ctx.add_artifact(secret, ArtifactKind.LOG)  # raises UnsafePathError
            raise AssertionError("unreachable")

    engine = Engine(store, {**build_line(), S.BUILD: Thief()}, clock=clock)
    run = engine.advance(engine.create_run(store.create_project("x").id).id)
    assert run.station(S.BUILD).latest.error is not None
    assert store.get_artifacts(run.id) == {}


# ---------------------------------------------------------------- crash recovery


class Crash(BaseException):
    """Simulates the process dying mid-station (not caught by the engine)."""


class Dies(Station):
    id = S.BUILD

    def run(self, ctx: StationContext) -> StationOutcome:
        raise Crash()


def test_recovery_marks_interrupted_station_failed_and_run_halted(
    store: ProjectStore, clock: FakeClock
) -> None:
    engine = Engine(store, {**build_line(), S.BUILD: Dies()}, clock=clock)
    run_id = engine.create_run(store.create_project("x").id).id
    with pytest.raises(Crash):
        engine.advance(run_id)
    assert store.get_run(run_id).station(S.BUILD).status is StationStatus.RUNNING

    reopened_store = ProjectStore(store.root, clock=clock)
    stations = build_line()
    engine2 = Engine(reopened_store, stations, clock=clock)
    run = engine2.get(run_id)
    assert run.status is RunStatus.HALTED
    assert run.station(S.BUILD).status is StationStatus.FAILED
    attempt = run.station(S.BUILD).latest
    assert attempt.error == "interrupted"
    assert attempt.status is StationStatus.FAILED
    assert attempt.finished_at is not None
    assert run.station(S.INTAKE).status is StationStatus.PASSED
    assert reopened_store.get_run(run_id) == run
    events = engine2.events(run_id)
    assert [e.seq for e in events] == list(range(1, len(events) + 1))
    assert events[-1].type is EventType.RUN_STATUS

    assert engine2.advance(run_id) == run  # halted: no-op
    done = engine2.retry(run_id)  # a manual retry continues the line
    assert done.status is RunStatus.COMPLETED
    assert stations[S.INTAKE].call_count == 0  # upstream was not re-run


def test_recovery_is_idempotent(store: ProjectStore, clock: FakeClock) -> None:
    engine = Engine(store, {**build_line(), S.BUILD: Dies()}, clock=clock)
    run_id = engine.create_run(store.create_project("x").id).id
    with pytest.raises(Crash):
        engine.advance(run_id)
    first = Engine(ProjectStore(store.root, clock=clock), build_line(), clock=clock).get(run_id)
    second = Engine(ProjectStore(store.root, clock=clock), build_line(), clock=clock).get(run_id)
    assert first == second


def test_recovery_of_run_stuck_between_stations_lets_advance_resume(
    store: ProjectStore, clock: FakeClock
) -> None:
    engine = Engine(store, build_line(), clock=clock)
    run_id = engine.create_run(store.create_project("x").id).id
    run = engine.get(run_id)
    store.save_run(run.model_copy(update={"status": RunStatus.RUNNING}))  # crash between commits
    stations = build_line()
    engine2 = Engine(ProjectStore(store.root, clock=clock), stations, clock=clock)
    assert engine2.get(run_id).status is RunStatus.HALTED
    assert engine2.advance(run_id).status is RunStatus.COMPLETED


def test_state_survives_reopen(store: ProjectStore, clock: FakeClock) -> None:
    h = Harness(store, clock, {S.BUILD: [fail()]})
    run = h.engine.advance(h.run_id)
    engine2 = Engine(ProjectStore(store.root, clock=clock), build_line(), clock=clock)
    assert engine2.get(h.run_id) == run
    assert engine2.events(h.run_id) == h.engine.events(h.run_id)
