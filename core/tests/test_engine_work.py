"""R12: work the line asks of the AI (WAITING_AGENT) and what the AI hands in (submit)."""

from __future__ import annotations

import pytest

from cadai_core.contracts import (
    ArtifactKind,
    EventType,
    LinePolicy,
    Run,
    RunStatus,
    StationId,
    StationStatus,
)
from cadai_core.line.engine import (
    AttemptLimitError,
    Engine,
    InvalidOperation,
    InvalidSubmission,
)
from cadai_core.line.fakes import build_line, fail, need, ok, work
from cadai_core.store import SUBMISSION_MAX_BYTES, ProjectStore
from tests.conftest import FakeClock

S = StationId


class Rig:
    def __init__(self, store: ProjectStore, clock: FakeClock, scripts, policy=None) -> None:
        self.store = store
        self.log: list[StationId] = []
        self.stations = build_line(scripts, log=self.log)
        self.engine = Engine(store, self.stations, policy, clock=clock)
        self.rid = self.engine.create_run(store.create_project("p").id).id
        self.events: list = []
        self.engine.subscribe(self.events.append)

    def run(self) -> Run:
        return self.engine.get(self.rid)

    def status(self, sid: StationId) -> StationStatus:
        return self.run().station(sid).status

    def read(self, sid: StationId, work_id: str) -> str | None:
        art = self.store.latest_submission(self.rid, sid, work_id)
        return None if art is None else self.store.artifact_path(self.rid, art).read_text()


@pytest.fixture
def make(store: ProjectStore, clock: FakeClock):
    def factory(scripts=None, policy=None) -> Rig:
        return Rig(store, clock, {S.ANALYSIS: [need("brief")]} if scripts is None else scripts, policy)

    return factory


def test_a_station_returning_work_waits_for_the_agent_and_nothing_below_runs(make) -> None:
    h = make()
    run = h.engine.advance(h.rid)
    assert run.status is RunStatus.WAITING_AGENT
    assert run.halted_at is S.ANALYSIS
    assert h.status(S.ANALYSIS) is StationStatus.WAITING_AGENT
    latest = run.station(S.ANALYSIS).latest
    assert [w.id for w in latest.work] == ["brief"] and latest.current and latest.error is None
    assert h.log == [S.INTAKE, S.ANALYSIS]
    assert all(s.status is StationStatus.PENDING for s in run.stations[2:])


def test_submit_is_stored_versioned_and_never_runs_anything(make) -> None:
    h = make()
    h.engine.advance(h.rid)
    calls = len(h.log)
    before = h.run()
    after = h.engine.submit(h.rid, S.ANALYSIS, "brief", "first")
    assert after.revision == before.revision + 1  # a commit, but no station changed
    assert after.stations == before.stations and after.status is before.status
    h.engine.submit(h.rid, S.ANALYSIS, "brief", "second")
    assert len(h.log) == calls
    assert h.read(S.ANALYSIS, "brief") == "second"
    versions = sorted(
        a.meta["version"] for a in h.store.get_artifacts(h.rid).values()
        if a.kind is ArtifactKind.SUBMISSION
    )
    assert versions == [1, 2]
    added = [e for e in h.events if e.type is EventType.SUBMISSION_ADDED]
    assert [e.payload["version"] for e in added] == [1, 2]
    assert all(e.station is S.ANALYSIS and e.payload["work_id"] == "brief" for e in added)
    assert [e.seq for e in h.engine.events(h.rid)][1:] == [e.seq for e in h.events]
    assert all(e.payload["revision"] == after.revision + i for i, e in enumerate(added))


def test_advance_retries_the_waiting_station_which_then_reads_the_latest(make) -> None:
    h = make()
    h.engine.advance(h.rid)
    h.engine.submit(h.rid, S.ANALYSIS, "brief", "good")
    assert h.status(S.ANALYSIS) is StationStatus.WAITING_AGENT  # submit alone moves nothing
    run = h.engine.advance(h.rid)
    assert run.status is RunStatus.COMPLETED
    analysis = run.station(S.ANALYSIS)
    assert [a.status for a in analysis.attempts] == [
        StationStatus.WAITING_AGENT, StationStatus.PASSED]
    assert [a.current for a in analysis.attempts] == [False, True]


def test_advance_without_a_submission_stays_waiting_and_counts_an_attempt(make) -> None:
    h = make()
    h.engine.advance(h.rid)
    run = h.engine.advance(h.rid)
    assert run.status is RunStatus.WAITING_AGENT
    assert len(run.station(S.ANALYSIS).attempts) == 2


def test_waiting_for_work_is_not_a_failed_attempt_and_spares_the_auto_retry_budget(make) -> None:
    scripts = {S.ANALYSIS: [fail(auto_fixable=True), work("brief"), work("brief"), ok()]}
    h = make(scripts, LinePolicy(max_auto_retries=1))
    run = h.engine.advance(h.rid)
    # attempt 1 failed and was retried automatically (1 of 1); attempt 2 asked for work
    assert run.status is RunStatus.WAITING_AGENT
    h.engine.advance(h.rid)  # attempt 3: still work, not counted as an automatic retry
    run = h.engine.advance(h.rid)  # attempt 4: passes
    assert run.status is RunStatus.COMPLETED


def test_the_attempt_cap_applies_to_waiting_and_changes_nothing_when_hit(make) -> None:
    h = make({S.ANALYSIS: [work("brief")]}, LinePolicy(max_attempts_per_station=2))
    h.engine.advance(h.rid)
    h.engine.advance(h.rid)
    before, n = h.run(), len(h.events)
    with pytest.raises(AttemptLimitError):
        h.engine.advance(h.rid)
    assert h.run() == before and len(h.events) == n


@pytest.mark.parametrize("state", ["completed", "cancelled"])
def test_submit_is_refused_when_the_run_is_over(make, state) -> None:
    h = make({})
    if state == "completed":
        h.engine.advance(h.rid)
    else:
        h.engine.cancel(h.rid)
    n = len(h.events)
    with pytest.raises(InvalidOperation, match=state):
        h.engine.submit(h.rid, S.BUILD, "source", "x")
    assert len(h.events) == n and h.store.get_artifacts(h.rid).get("x") is None
    assert not any(a.kind is ArtifactKind.SUBMISSION
                   for a in h.store.get_artifacts(h.rid).values())


def test_submit_is_accepted_in_idle_halted_waiting_user_for_any_station(make) -> None:
    from cadai_core.line.fakes import ask

    idle = make({})
    idle.engine.submit(idle.rid, S.BUILD, "source", "early")  # before ANALYSIS even asks
    assert idle.read(S.BUILD, "source") == "early"

    halted = make({S.BUILD: [fail()]})
    halted.engine.advance(halted.rid)
    assert halted.run().status is RunStatus.HALTED
    halted.engine.submit(halted.rid, S.BUILD, "source", "fixed")
    assert halted.read(S.BUILD, "source") == "fixed"

    waiting = make({S.ANALYSIS: [ask("q")]})
    waiting.engine.advance(waiting.rid)
    waiting.engine.submit(waiting.rid, S.ROUTE, "x", "y")
    assert waiting.read(S.ROUTE, "x") == "y"


def test_submit_is_refused_while_running_without_waiting_for_the_station(
    store: ProjectStore, clock: FakeClock
) -> None:
    import threading

    from cadai_core.line.api import Station
    from cadai_core.line.fakes import ScriptedStation

    class Slow(Station):
        id = S.BUILD

        def __init__(self) -> None:
            self.started, self.release = threading.Event(), threading.Event()

        def run(self, ctx):
            self.started.set()
            assert self.release.wait(10)
            return ScriptedStation(S.BUILD, [ok()]).run(ctx)

    slow = Slow()
    engine = Engine(store, {**build_line(), S.BUILD: slow}, clock=clock)
    rid = engine.create_run(store.create_project("p").id).id
    t = threading.Thread(target=engine.advance, args=(rid,))
    t.start()
    try:
        assert slow.started.wait(10)
        with pytest.raises(InvalidOperation, match="running"):
            engine.submit(rid, S.BUILD, "source", "x")  # returns at once, does not block
    finally:
        slow.release.set()
        t.join(10)


@pytest.mark.parametrize(("work_id", "content", "match"), [
    ("Brief", "x", "work_id"), ("", "x", "work_id"), ("1a", "x", "work_id"),
    ("a-b", "x", "work_id"), ("brief", "", "empty"), ("brief", "  \n", "empty"),
    ("brief", "x" * (SUBMISSION_MAX_BYTES + 1), "limit"),
    ("brief", "\ud800", "UTF-8"),
])
def test_a_malformed_submission_is_refused_and_changes_nothing(
    make, work_id, content, match
) -> None:
    h = make()
    n = len(h.events)
    with pytest.raises(InvalidSubmission, match=match):
        h.engine.submit(h.rid, S.ANALYSIS, work_id, content)
    assert len(h.events) == n


def test_the_largest_allowed_submission_is_accepted(make) -> None:
    h = make()
    h.engine.submit(h.rid, S.ANALYSIS, "brief", "é" * (SUBMISSION_MAX_BYTES // 2))
    assert len(h.read(S.ANALYSIS, "brief").encode()) == SUBMISSION_MAX_BYTES


def test_answer_waive_and_retry_on_a_waiting_agent_run(make) -> None:
    h = make()
    h.engine.advance(h.rid)
    before, n = h.run(), len(h.events)
    with pytest.raises(InvalidOperation, match="waits for work from the AI"):
        h.engine.answer(h.rid, {"q": "1"})
    with pytest.raises(InvalidOperation, match="waiting_agent"):
        h.engine.waive(h.rid, S.ANALYSIS, ["x"], "because")
    assert h.run() == before and len(h.events) == n


def test_rerun_after_a_bad_submission_uses_the_corrected_one(make) -> None:
    h = make()
    h.engine.advance(h.rid)
    h.engine.submit(h.rid, S.ANALYSIS, "brief", "bad")
    run = h.engine.advance(h.rid)
    assert run.status is RunStatus.HALTED and run.halted_at is S.ANALYSIS
    h.engine.submit(h.rid, S.ANALYSIS, "brief", "good")  # allowed while halted
    run = h.engine.rerun_from(h.rid, S.ANALYSIS)
    assert run.status is RunStatus.COMPLETED
    assert h.read(S.ANALYSIS, "brief") == "good"
    old = [a for a in h.store.get_artifacts(h.rid).values() if a.kind is ArtifactKind.SUBMISSION]
    assert len(old) == 2  # the bad one is still on disk


def test_submissions_survive_rerun_from_an_earlier_station(make) -> None:
    h = make()
    h.engine.advance(h.rid)
    h.engine.submit(h.rid, S.ANALYSIS, "brief", "good")
    h.engine.advance(h.rid)
    h.engine.rerun_from(h.rid, S.INTAKE)
    assert h.read(S.ANALYSIS, "brief") == "good"
    assert h.run().status is RunStatus.COMPLETED  # ANALYSIS found it again


def test_waiting_agent_can_be_cancelled_and_survives_a_restart(
    store: ProjectStore, clock: FakeClock, make
) -> None:
    h = make()
    h.engine.advance(h.rid)
    reopened = Engine(ProjectStore(store.root, clock=clock), h.stations, clock=clock)
    assert reopened.get(h.rid) == h.run()  # recovery leaves the resting state alone
    assert reopened.cancel(h.rid).status is RunStatus.CANCELLED


def test_rerun_from_a_later_station_than_the_waiting_one_is_refused(make) -> None:
    h = make()
    h.engine.advance(h.rid)
    before = h.run()
    with pytest.raises(InvalidOperation, match="has not run yet"):
        h.engine.rerun_from(h.rid, S.BUILD)
    assert h.run() == before


def test_submissions_are_plain_files_next_to_the_run_and_survive_a_restart(
    store: ProjectStore, clock: FakeClock, make
) -> None:
    h = make()
    h.engine.submit(h.rid, S.ANALYSIS, "brief", "one")
    h.engine.submit(h.rid, S.ANALYSIS, "brief", "two")
    base = store.run_dir(h.rid) / "submissions" / "01-analysis" / "brief"
    assert (base / "v1.txt").read_text() == "one" and (base / "v2.txt").read_text() == "two"
    reopened = Engine(ProjectStore(store.root, clock=clock), h.stations, clock=clock)
    assert reopened.get(h.rid) == h.run()
    again = reopened.submit(h.rid, S.ANALYSIS, "brief", "three")
    assert again.revision == h.run().revision + 1  # the old engine's view is one commit behind
    assert (base / "v3.txt").read_text() == "three"
    assert (base / "v1.txt").read_text() == "one"  # append-only: nothing was rewritten


def test_a_leftover_file_of_a_crashed_submit_is_replaced_by_the_next_one(
    store: ProjectStore, make
) -> None:
    h = make()
    folder = store.run_dir(h.rid) / "submissions" / "01-analysis" / "brief"
    folder.mkdir(parents=True)
    (folder / "v1.txt").write_text("half-written, never registered")
    h.engine.submit(h.rid, S.ANALYSIS, "brief", "real")
    assert h.read(S.ANALYSIS, "brief") == "real"
    assert (folder / "v1.txt").read_text() == "real"
