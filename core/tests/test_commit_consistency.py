"""Finding C: a commit is "events fsync'd, then run.json replaced"; a failure or a crash at any
write point must leave memory and disk in agreement, the log gap-free, and the run usable.

Injected failures come in two kinds. ``Crash`` is a ``BaseException`` that nothing in the
engine may catch: it stands for the process dying on the spot (the next test step reopens
the data directory with a fresh engine). ``OSError`` is a failure the live process survives
(disk full, I/O error): the same engine must stay consistent and usable.
"""

from __future__ import annotations

import os
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from cadai_core.contracts import ADVANCING, Event, RunStatus, StationId
from cadai_core.line.engine import Engine
from cadai_core.line.fakes import build_line, fail, ok
from cadai_core.store import ProjectStore

S = StationId
SCRIPT = {S.ANALYSIS: [ok(artifacts=["a.txt"])], S.BUILD: [fail(), ok()]}


@pytest.fixture(autouse=True)
def _no_fsync(monkeypatch: pytest.MonkeyPatch) -> None:
    """Crashes are simulated, not real: durability is modelled by the injection points, and
    skipping the (slow) fsync keeps the several hundred cases of this file fast."""
    monkeypatch.setattr(os, "fsync", lambda fd: None)


class Crash(BaseException):
    """The process dies here."""


class Injector:
    """Counts calls of the store's write methods and fails the ``at``-th call of ``target``."""

    TARGETS = ("append_events", "save_run", "_put_artifact")

    def __init__(self, store: ProjectStore) -> None:
        self.store = store
        self.counts: Counter[str] = Counter()
        self.target: str | None = None
        self.at = -1
        self.mode = ""
        for name in self.TARGETS:
            setattr(store, name, self._wrap(name, getattr(store, name)))

    def arm(self, target: str, at: int, mode: str) -> None:
        self.target, self.at, self.mode = target, at, mode
        self.counts.clear()

    def _wrap(self, name: str, real: Callable[..., Any]) -> Callable[..., Any]:
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            index = self.counts[name]
            self.counts[name] += 1
            if name != self.target or index != self.at:
                return real(*args, **kwargs)
            exc = Crash() if self.mode.startswith("crash") else OSError(f"injected {self.mode}")
            if self.mode.endswith("before"):
                raise exc
            real(*args, **kwargs)
            if self.mode.endswith("torn"):  # the last event of the batch is cut in half
                path = self.store.run_dir(args[0]) / "events.jsonl"
                path.write_bytes(path.read_bytes()[:-40])
            raise exc
        return wrapper


MODES = {
    "append_events": ["crash_before", "crash_after", "crash_torn", "io_before", "io_after"],
    "save_run": ["crash_before", "crash_after", "io_before", "io_after"],
    "_put_artifact": ["crash_before", "crash_after", "io_before", "io_after"],
}


def scenario(engine: Engine, store: ProjectStore) -> str:
    """Create a run, take it to a halt at BUILD, then retry it to the end."""
    pid = store.create_project("p").id
    rid = engine.create_run(pid).id
    engine.advance(rid)
    engine.submit(rid, S.BUILD, "source", "corrected")  # while halted: a commit of its own
    engine.retry(rid)
    return rid


def count_writes(tmp_path: Path) -> dict[str, int]:
    store = ProjectStore(tmp_path / "count")
    injector = Injector(store)
    engine = Engine(store, build_line(SCRIPT))
    scenario(engine, store)
    return dict(injector.counts)


def check_log(store: ProjectStore, engine: Engine, run_id: str) -> None:
    """The invariants a reopened (or surviving) run must satisfy."""
    run = engine.get(run_id)
    assert store.get_run(run_id) == run  # memory == disk
    events = list(engine.events(run_id))
    assert [e.seq for e in events] == list(range(1, len(events) + 1))  # gap-free, no repeats
    assert run.last_event_seq <= len(events)
    stamped = [e for e in events if "revision" in e.payload]
    assert all(e.payload["revision"] <= run.revision for e in stamped)
    # one commit = one revision: no state-changing event may appear twice for a revision
    keys = Counter((e.payload["revision"], e.type, e.station, e.attempt) for e in stamped)
    assert [k for k, n in keys.items() if n > 1] == []
    # revisions only grow along the log
    revisions = [e.payload["revision"] for e in stamped]
    assert revisions == sorted(revisions)
    assert not any(a.status.value == "running" for s in run.stations for a in s.attempts)
    manifest = store.get_artifacts(run_id)
    for e in events:  # an event never points at a submission that is not there
        if e.type.value == "submission_added":
            art = manifest[e.payload["artifact"]["id"]]
            assert store.artifact_path(run_id, art).is_file()


def finish(engine: Engine, run_id: str) -> None:
    """The run must be usable: it can be driven to completion."""
    for _ in range(6):
        run = engine.get(run_id)
        if run.status is RunStatus.COMPLETED:
            return
        if run.status is RunStatus.HALTED and run.halted_at is not None:
            engine.retry(run_id)
        else:
            engine.advance(run_id)
    assert engine.get(run_id).status is RunStatus.COMPLETED


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    if "write_point" not in metafunc.fixturenames:
        return
    # The number of writes depends on the scenario only; count it once, here.
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        totals = count_writes(Path(tmp))
    cases = [
        pytest.param((target, at, mode), id=f"{target}#{at}-{mode}")
        for target, modes in MODES.items()
        for mode in modes
        for at in range(totals[target])
    ]
    metafunc.parametrize("write_point", cases)


def test_a_crash_or_failure_at_any_write_point_leaves_a_consistent_usable_run(
    tmp_path: Path, write_point: tuple[str, int, str]
) -> None:
    target, at, mode = write_point
    root = tmp_path / "data"
    store = ProjectStore(root)
    injector = Injector(store)
    engine = Engine(store, build_line(SCRIPT))
    injector.arm(target, at, mode)

    crashed = False
    try:
        scenario(engine, store)
    except Crash:
        crashed = True
    except OSError:
        pass  # a surviving process: this engine carries on below
    assert (mode.startswith("crash")) == crashed or at >= injector.counts[target]

    if crashed:  # the process died: all that is left is the disk
        store = ProjectStore(root)
        engine = Engine(store, build_line(SCRIPT))
    injector.arm("", -1, "")
    for run_id in store.list_run_ids():
        check_log(store, engine, run_id)
        finish(engine, run_id)
        check_log(store, engine, run_id)
        assert all(s.status in ADVANCING for s in engine.get(run_id).stations)
    if not crashed:
        reopened = Engine(ProjectStore(root), build_line(SCRIPT))
        for run_id in store.list_run_ids():
            assert reopened.get(run_id) == engine.get(run_id)
            check_log(reopened._store, reopened, run_id)


def test_a_failed_save_does_not_publish_or_leave_events_behind(tmp_path: Path) -> None:
    store = ProjectStore(tmp_path / "data")
    injector = Injector(store)
    engine = Engine(store, build_line(SCRIPT))
    pid = store.create_project("p").id
    rid = engine.create_run(pid).id
    seen: list[Event] = []
    engine.subscribe(seen.append)
    before, log_before = engine.get(rid), engine.events(rid)
    injector.arm("save_run", 0, "io_before")
    with pytest.raises(OSError):
        engine.advance(rid)
    assert engine.get(rid) == before == store.get_run(rid)
    assert engine.events(rid) == log_before and seen == []  # nothing leaked
    injector.arm("", -1, "")
    assert engine.advance(rid).status is RunStatus.HALTED  # not stuck: seq reused cleanly
    check_log(store, engine, rid)


def test_a_failed_rollback_drops_the_cached_state_so_the_next_call_reloads_from_disk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ProjectStore(tmp_path / "data")
    injector = Injector(store)
    engine = Engine(store, build_line(SCRIPT))
    rid = engine.create_run(store.create_project("p").id).id
    injector.arm("save_run", 0, "io_before")
    monkeypatch.setattr(store, "truncate_events_after",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("rollback failed")))
    with pytest.raises(OSError, match="injected"):
        engine.advance(rid)
    monkeypatch.undo()
    injector.arm("", -1, "")
    assert engine.advance(rid).status is RunStatus.HALTED
    check_log(store, engine, rid)
