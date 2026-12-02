"""Rule R11 (waive), PASSED_WAIVED next to R1/R5/R6/R9, and ``StationContext.inputs()``."""

from __future__ import annotations

import pytest

from cadai_core.contracts import (
    ArtifactKind,
    Check,
    CheckStatus,
    EventType,
    GateResult,
    RunStatus,
    StationId,
    StationOutcome,
    StationStatus,
)
from cadai_core.line.api import Station, StationContext
from cadai_core.line.engine import Engine, InvalidOperation, InvalidWaiver
from cadai_core.line.fakes import boom, build_line, fail, ok
from cadai_core.store import ProjectStore
from tests.conftest import FakeClock
from tests.test_engine import Harness

S = StationId
W = StationStatus.PASSED_WAIVED


@pytest.fixture
def make(store: ProjectStore, clock: FakeClock):
    def _make(scripts=None, policy=None) -> Harness:
        return Harness(store, clock, scripts, policy)

    return _make


def snapshot(h: Harness) -> tuple[str, int]:
    return h.engine.get(h.run_id).model_dump_json(), len(h.engine.events(h.run_id))


# ---------------------------------------------------------------- the happy path


def test_waiving_the_only_blocking_check_passes_the_station_and_the_line_can_advance(make) -> None:
    h = make({S.BUILD: [fail(waivable=True)]})
    halted = h.engine.advance(h.run_id)
    assert halted.status is RunStatus.HALTED and halted.halted_at is S.BUILD

    run = h.engine.waive(h.run_id, S.BUILD, ["dim"], "  looks fine to me ")

    state = run.station(S.BUILD)
    assert state.status is W and state.latest.status is W and state.latest.current
    assert [(w.check_id, w.reason) for w in state.latest.waivers] == [("dim", "looks fine to me")]
    assert state.latest.gate is not None and not state.latest.gate.passed  # evidence untouched
    assert run.revision == halted.revision + 1
    assert run.status is RunStatus.HALTED and run.halted_at is None  # waive does not advance
    assert h.attempts(S.BUILD) == 1 and h.attempts(S.NUMERIC_VERIFY) == 0
    event = h.engine.events(h.run_id)[-1]
    assert event.type is EventType.STATION_WAIVED
    assert (event.station, event.attempt) == (S.BUILD, 1)
    assert event.payload["check_ids"] == ["dim"] and event.payload["remaining"] == []
    assert event.payload["revision"] == run.revision

    done = h.engine.advance(h.run_id)
    assert done.status is RunStatus.COMPLETED  # R9: PASSED_WAIVED counts as advancing
    assert done.station(S.BUILD).status is W
    assert h.attempts(S.BUILD) == 1 and h.attempts(S.DELIVER) == 1


def test_a_waived_last_station_completes_on_advance(make) -> None:
    h = make({S.DELIVER: [fail(waivable=True)]})
    h.engine.advance(h.run_id)
    run = h.engine.waive(h.run_id, S.DELIVER, ["dim"], "ship it")
    assert run.status is RunStatus.HALTED
    assert h.engine.advance(h.run_id).status is RunStatus.COMPLETED


def test_waivers_survive_a_restart(make, store: ProjectStore, clock: FakeClock) -> None:
    h = make({S.BUILD: [fail(waivable=True)]})
    h.engine.advance(h.run_id)
    run = h.engine.waive(h.run_id, S.BUILD, ["dim"], "accepted")
    reopened = Engine(ProjectStore(store.root, clock=clock), h.stations, clock=clock)
    assert reopened.get(h.run_id) == run
    assert reopened.advance(h.run_id).status is RunStatus.COMPLETED


# ---------------------------------------------------------------- refusals change nothing


def test_waive_is_refused_when_the_station_stopped_on_an_error(make) -> None:
    h = make({S.BUILD: [boom()]})
    h.engine.advance(h.run_id)
    before = snapshot(h)
    with pytest.raises(InvalidOperation, match="error"):
        h.engine.waive(h.run_id, S.BUILD, ["dim"], "please")
    assert snapshot(h) == before


def test_waive_is_refused_for_a_check_that_is_not_waivable(make) -> None:
    h = make({S.BUILD: [fail()]})
    h.engine.advance(h.run_id)
    before = snapshot(h)
    with pytest.raises(InvalidWaiver, match="cannot be waived"):
        h.engine.waive(h.run_id, S.BUILD, ["dim"], "please")
    assert snapshot(h) == before
    assert h.engine.get(h.run_id).station(S.BUILD).status is StationStatus.FAILED


def test_waive_is_all_or_nothing_when_one_listed_check_is_not_waivable(make) -> None:
    h = make({S.BUILD: [fail(checks=[("a", True), ("b", False)])]})
    h.engine.advance(h.run_id)
    before = snapshot(h)
    with pytest.raises(InvalidWaiver):
        h.engine.waive(h.run_id, S.BUILD, ["a", "b"], "both")
    assert snapshot(h) == before


def test_waive_is_refused_for_an_unknown_check(make) -> None:
    h = make({S.BUILD: [fail(waivable=True)]})
    h.engine.advance(h.run_id)
    before = snapshot(h)
    with pytest.raises(InvalidWaiver, match="unknown check"):
        h.engine.waive(h.run_id, S.BUILD, ["nope"], "please")
    assert snapshot(h) == before


class OptionalCheckStation(Station):
    """Fails on ``dim``; also reports a passed and an optional failed check, all waivable."""

    id = S.BUILD

    def run(self, ctx: StationContext) -> StationOutcome:
        checks = (
            Check(id="fine", label="F", status=CheckStatus.PASSED, waivable=True),
            Check(id="opt", label="O", status=CheckStatus.FAILED, required=False,
                  message="meh", waivable=True),
            Check(id="dim", label="D", status=CheckStatus.FAILED, message="off", waivable=True),
        )
        return StationOutcome(gate=GateResult(checks=checks, summary="dim off"))


def test_waive_is_refused_for_checks_that_are_not_blocking(
    store: ProjectStore, clock: FakeClock
) -> None:
    stations = build_line()
    stations[S.BUILD] = OptionalCheckStation()
    engine = Engine(store, stations, clock=clock)
    run_id = engine.create_run(store.create_project("p").id).id
    engine.advance(run_id)
    before = engine.get(run_id)
    for check_id in ("fine", "opt"):
        with pytest.raises(InvalidWaiver, match="not blocking"):
            engine.waive(run_id, S.BUILD, [check_id], "please")
    assert engine.get(run_id) == before
    assert engine.waive(run_id, S.BUILD, ["dim"], "please").station(S.BUILD).status is W


@pytest.mark.parametrize(
    ("ids", "reason"), [([], "fine reason"), (["dim"], "  ok"), (["dim"], "")]
)
def test_waive_needs_ids_and_a_reason(make, ids: list[str], reason: str) -> None:
    h = make({S.BUILD: [fail(waivable=True)]})
    h.engine.advance(h.run_id)
    before = snapshot(h)
    with pytest.raises(InvalidWaiver):
        h.engine.waive(h.run_id, S.BUILD, ids, reason)
    assert snapshot(h) == before


def test_waive_is_refused_in_the_wrong_run_state_or_station(make) -> None:
    h = make({S.BUILD: [fail(waivable=True)], S.SLICE: [fail(waivable=True)]})
    with pytest.raises(InvalidOperation, match="idle"):
        h.engine.waive(h.run_id, S.BUILD, ["dim"], "early")
    h.engine.advance(h.run_id)
    before = snapshot(h)
    for station in (S.INTAKE, S.SLICE):  # passed station; station not reached yet
        with pytest.raises(InvalidOperation, match="not at"):
            h.engine.waive(h.run_id, station, ["dim"], "wrong place")
    assert snapshot(h) == before

    h.engine.waive(h.run_id, S.BUILD, ["dim"], "fine")
    with pytest.raises(InvalidOperation):  # already waived: nothing is halted any more
        h.engine.waive(h.run_id, S.BUILD, ["dim"], "again")

    h.engine.advance(h.run_id)  # halts at SLICE
    h.engine.cancel(h.run_id)
    with pytest.raises(InvalidOperation, match="cancelled"):
        h.engine.waive(h.run_id, S.SLICE, ["dim"], "too late")


def test_waiving_a_check_twice_is_refused(make) -> None:
    h = make({S.BUILD: [fail(checks=[("a", True), ("b", True)])]})
    h.engine.advance(h.run_id)
    h.engine.waive(h.run_id, S.BUILD, ["a"], "first")
    before = snapshot(h)
    with pytest.raises(InvalidWaiver, match="already waived"):
        h.engine.waive(h.run_id, S.BUILD, ["a"], "again")
    assert snapshot(h) == before


# ---------------------------------------------------------------- partial acceptance


def test_partial_waiver_keeps_the_station_failed_and_records_the_acceptance(make) -> None:
    h = make({S.BUILD: [fail(checks=[("a", True), ("b", True), ("c", False)])]})
    h.engine.advance(h.run_id)

    run = h.engine.waive(h.run_id, S.BUILD, ["a"], "a is cosmetic")
    state = run.station(S.BUILD)
    assert state.status is StationStatus.FAILED and run.halted_at is S.BUILD
    assert run.status is RunStatus.HALTED
    assert [w.check_id for w in state.latest.waivers] == ["a"]
    assert h.engine.events(h.run_id)[-1].payload["remaining"] == ["b", "c"]
    assert h.engine.advance(h.run_id) == run  # still a no-op: the line is not released

    run = h.engine.waive(h.run_id, S.BUILD, ["b"], "b too")
    assert run.station(S.BUILD).status is StationStatus.FAILED  # c cannot be waived
    assert [w.check_id for w in run.station(S.BUILD).latest.waivers] == ["a", "b"]
    with pytest.raises(InvalidWaiver, match="cannot be waived"):
        h.engine.waive(h.run_id, S.BUILD, ["c"], "no way")


def test_partial_waivers_complete_over_two_calls(make) -> None:
    h = make({S.BUILD: [fail(checks=[("a", True), ("b", True)])]})
    h.engine.advance(h.run_id)
    h.engine.waive(h.run_id, S.BUILD, ["a"], "first")
    run = h.engine.waive(h.run_id, S.BUILD, ["b"], "second")
    assert run.station(S.BUILD).status is W and run.halted_at is None
    assert h.engine.advance(h.run_id).status is RunStatus.COMPLETED


# ---------------------------------------------------------------- R5 / R6 with waivers


def test_rerun_from_a_waived_station_supersedes_its_attempt_but_keeps_the_waiver(make) -> None:
    h = make({S.BUILD: [fail(waivable=True), ok()]})
    h.engine.advance(h.run_id)
    h.engine.waive(h.run_id, S.BUILD, ["dim"], "fine for now")
    h.engine.advance(h.run_id)
    assert h.engine.get(h.run_id).status is RunStatus.COMPLETED

    run = h.engine.rerun_from(h.run_id, S.BUILD)

    build = run.station(S.BUILD)
    first, second = build.attempts
    assert first.status is W and not first.current
    assert [w.check_id for w in first.waivers] == ["dim"]  # evidence is never deleted
    assert second.status is StationStatus.PASSED and second.current and not second.waivers
    assert build.status is StationStatus.PASSED
    assert run.status is RunStatus.COMPLETED


def test_retry_of_a_waived_station_reruns_it_and_everything_after(make) -> None:
    h = make({S.BUILD: [fail(waivable=True), fail()]})
    h.engine.advance(h.run_id)
    h.engine.waive(h.run_id, S.BUILD, ["dim"], "okay")
    h.engine.advance(h.run_id)
    assert h.attempts(S.DELIVER) == 1

    run = h.engine.retry(h.run_id, S.BUILD)  # the second attempt fails without a waiver

    assert run.status is RunStatus.HALTED and run.halted_at is S.BUILD
    first = run.station(S.BUILD).attempts[0]
    assert first.status is W and not first.current and first.waivers
    assert all(not a.current for a in run.station(S.DELIVER).attempts)
    assert run.station(S.DELIVER).status is StationStatus.PENDING
    assert run.station(S.BUILD).latest.waivers == ()  # a new attempt needs a new decision


def test_waiver_is_per_attempt_a_retry_after_a_partial_waiver_starts_clean(make) -> None:
    h = make({S.BUILD: [fail(checks=[("a", True), ("b", False)]), fail(checks=[("a", True)])]})
    h.engine.advance(h.run_id)
    h.engine.waive(h.run_id, S.BUILD, ["a"], "accepted a")
    run = h.engine.retry(h.run_id)
    assert run.station(S.BUILD).latest.waivers == ()
    assert run.station(S.BUILD).attempts[0].waivers != ()
    run = h.engine.waive(h.run_id, S.BUILD, ["a"], "accepted a again")
    assert run.station(S.BUILD).status is W


# ---------------------------------------------------------------- StationContext.inputs()


class InputsProbe(Station):
    def __init__(self, station_id: StationId) -> None:
        self.id = station_id
        self.seen: list[list[str]] = []
        self.artifacts_seen: list[int] = []

    def run(self, ctx: StationContext) -> StationOutcome:
        self.seen.append([ctx.artifact_path(a).read_text() for a in ctx.inputs()])
        self.artifacts_seen.append(len(ctx.artifacts()))
        gate = GateResult(checks=(Check(id="ok", label="ok", status=CheckStatus.PASSED),),
                          summary="fine")
        return StationOutcome(gate=gate)


def add_input(store: ProjectStore, run_id: str, name: str, text: str) -> str:
    folder = store.run_dir(run_id) / "inputs" / name
    folder.mkdir(parents=True)
    target = folder / "input.txt"
    target.write_text(text)
    art = store.register_artifact(
        run_id, target, ArtifactKind.INPUT_TEXT, S.INTAKE, 1, {"input": True}
    )
    return art.id


def test_inputs_are_visible_to_every_station_including_intake_oldest_first(
    store: ProjectStore, clock: FakeClock
) -> None:
    probes = {sid: InputsProbe(sid) for sid in (S.INTAKE, S.BUILD)}
    stations = build_line()
    stations.update(probes)
    engine = Engine(store, stations, clock=clock)
    run_id = engine.create_run(store.create_project("p").id).id
    first = add_input(store, run_id, "one", "first")
    second = add_input(store, run_id, "two", "second")
    # A file a station registered itself is not a user input.
    other = store.run_dir(run_id) / "stations" / "note.txt"
    other.parent.mkdir(parents=True)
    other.write_text("not an input")
    store.register_artifact(run_id, other, ArtifactKind.INPUT_TEXT, S.ANALYSIS, 1)

    engine.advance(run_id)

    assert probes[S.INTAKE].seen == [["first", "second"]]
    assert probes[S.BUILD].seen == [["first", "second"]]
    assert probes[S.INTAKE].artifacts_seen == [0]  # inputs are not "artifacts of upstream"
    assert first != second


def test_inputs_is_empty_without_user_input(store: ProjectStore, clock: FakeClock) -> None:
    probe = InputsProbe(S.INTAKE)
    stations = build_line()
    stations[S.INTAKE] = probe
    engine = Engine(store, stations, clock=clock)
    run_id = engine.create_run(store.create_project("p").id).id
    engine.advance(run_id)
    assert probe.seen == [[]]
