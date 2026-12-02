"""Finding A: one damaged file must not stop the daemon; it is skipped, marked and listed.

A torn LAST log line (a crash) is trimmed silently; damage anywhere else is never swallowed.
"""

# ruff: noqa: RUF059  (helpers return a tuple; each test uses the parts it needs)
from __future__ import annotations

import json
from pathlib import Path

import pytest

from cadai_core.contracts import SCHEMA_VERSION, RunStatus, StationId
from cadai_core.line.engine import Engine
from cadai_core.line.fakes import build_line
from cadai_core.store import CorruptDataError, ProjectStore, SchemaVersionError
from tests.conftest import FakeClock

S = StationId


def two_runs(root: Path, clock: FakeClock) -> tuple[Engine, str, str, str]:
    """A healthy project with two completed runs; returns (engine, project, run a, run b)."""
    store = ProjectStore(root, clock=clock)
    engine = Engine(store, build_line(), clock=clock)
    pid = store.create_project("healthy").id
    a, b = engine.create_run(pid).id, engine.create_run(pid).id
    engine.advance(a)
    engine.advance(b)
    return engine, pid, a, b


def reopen(root: Path, clock: FakeClock) -> tuple[ProjectStore, Engine]:
    store = ProjectStore(root, clock=clock)
    return store, Engine(store, build_line(), clock=clock)


def damage_middle_of_log(store: ProjectStore, run_id: str) -> None:
    path = store.run_dir(run_id) / "events.jsonl"
    lines = path.read_text().splitlines()
    lines[len(lines) // 2] = '{"seq": 3, "oops'
    path.write_text("\n".join(lines) + "\n")


def test_a_corrupt_event_log_in_the_middle_skips_only_that_run(
    tmp_path: Path, clock: FakeClock
) -> None:
    root = tmp_path / "data"
    engine, pid, bad, good = two_runs(root, clock)
    damage_middle_of_log(engine._store, bad)

    store, engine = reopen(root, clock)  # must not raise
    assert engine.get(good).status is RunStatus.COMPLETED
    items = store.corrupt_items()
    assert [(i.kind, i.id, i.project_id) for i in items] == [("run", bad, pid)]
    assert "events.jsonl" in items[0].message and "line" in items[0].message
    with pytest.raises(CorruptDataError, match="events.jsonl"):
        engine.get(bad)
    with pytest.raises(CorruptDataError):
        engine.advance(bad)
    # the healthy run keeps working, and so does creating new runs in the same project
    assert engine.rerun_from(good, S.BUILD).status is RunStatus.COMPLETED
    assert engine.create_run(pid).status is RunStatus.IDLE


def test_a_corrupt_run_json_skips_only_that_run(tmp_path: Path, clock: FakeClock) -> None:
    root = tmp_path / "data"
    engine, pid, bad, good = two_runs(root, clock)
    (engine._store.run_dir(bad) / "run.json").write_text('{"id": "r_half')
    store, engine = reopen(root, clock)
    assert [(i.kind, i.id) for i in store.corrupt_items()] == [("run", bad)]
    assert "run.json" in store.corrupt_items()[0].message
    assert engine.get(good).status is RunStatus.COMPLETED
    with pytest.raises(CorruptDataError):
        store.get_run(bad)


def test_a_corrupt_project_json_skips_the_project_and_its_runs_only(
    tmp_path: Path, clock: FakeClock
) -> None:
    root = tmp_path / "data"
    engine, pid, a, b = two_runs(root, clock)
    other = engine._store.create_project("other").id
    run = engine.create_run(other).id
    (root / "projects" / pid / "project.json").write_text("not json at all")

    store, engine = reopen(root, clock)
    assert [(i.kind, i.id) for i in store.corrupt_items()] == [("project", pid)]
    assert "project.json" in store.corrupt_items()[0].message
    assert [p.id for p in store.list_projects()] == [other]
    assert engine.get(run).status is RunStatus.IDLE
    with pytest.raises(CorruptDataError):
        store.get_project(pid)
    with pytest.raises(CorruptDataError):
        engine.create_run(pid)


def test_a_project_from_a_newer_program_is_listed_with_the_update_hint(
    tmp_path: Path, clock: FakeClock
) -> None:
    root = tmp_path / "data"
    engine, pid, a, b = two_runs(root, clock)
    path = root / "projects" / pid / "project.json"
    data = json.loads(path.read_text())
    data["schema_version"] = SCHEMA_VERSION + 1
    data["a_field_from_the_future"] = 1
    path.write_text(json.dumps(data))
    store, _ = reopen(root, clock)
    (item,) = store.corrupt_items()
    assert item.kind == "project" and "Update cadai-maker" in item.message
    with pytest.raises(SchemaVersionError, match="Update cadai-maker"):
        store.get_project(pid)


def test_a_torn_last_line_is_trimmed_silently_and_the_run_stays_usable(
    tmp_path: Path, clock: FakeClock
) -> None:
    root = tmp_path / "data"
    engine, pid, a, b = two_runs(root, clock)
    path = engine._store.run_dir(a) / "events.jsonl"
    complete = path.read_bytes()
    path.write_bytes(complete + b'{"seq": 9999, "run_id": "r_x", "ty')  # a crash mid-write

    store, engine = reopen(root, clock)
    assert store.corrupt_items() == ()
    assert [e.seq for e in engine.events(a)] == list(range(1, len(complete.splitlines()) + 1))
    engine.rerun_from(a, S.BUILD)  # appends: repairs the tail
    seqs = [e.seq for e in engine.events(a)]
    assert seqs == list(range(1, len(seqs) + 1))
    assert b"9999" not in path.read_bytes()


def test_a_bad_last_line_that_is_terminated_is_corruption_not_a_torn_write(
    tmp_path: Path, clock: FakeClock
) -> None:
    root = tmp_path / "data"
    engine, pid, a, b = two_runs(root, clock)
    path = engine._store.run_dir(a) / "events.jsonl"
    path.write_bytes(path.read_bytes() + b"garbage\n")
    store, _ = reopen(root, clock)
    assert [i.id for i in store.corrupt_items()] == [a]


def test_a_gap_in_the_sequence_is_corruption(tmp_path: Path, clock: FakeClock) -> None:
    root = tmp_path / "data"
    engine, pid, a, b = two_runs(root, clock)
    path = engine._store.run_dir(a) / "events.jsonl"
    lines = path.read_text().splitlines()
    del lines[3]
    path.write_text("\n".join(lines) + "\n")
    store, _ = reopen(root, clock)
    assert [i.id for i in store.corrupt_items()] == [a]
    assert "sequence" in store.corrupt_items()[0].message


def test_a_run_json_that_is_ahead_of_its_log_is_corruption(
    tmp_path: Path, clock: FakeClock
) -> None:
    root = tmp_path / "data"
    engine, pid, a, b = two_runs(root, clock)
    path = engine._store.run_dir(a) / "events.jsonl"
    lines = path.read_text().splitlines()
    path.write_text("\n".join(lines[:-3]) + "\n")  # events lost although run.json has them
    store, _ = reopen(root, clock)
    assert [i.id for i in store.corrupt_items()] == [a]
    assert "run.json" in store.corrupt_items()[0].message


def test_a_run_that_became_corrupt_while_running_is_reported_not_crashed(
    tmp_path: Path, clock: FakeClock
) -> None:
    root = tmp_path / "data"
    engine, pid, a, b = two_runs(root, clock)
    (engine._store.run_dir(b) / "run.json").write_text("{")
    with pytest.raises(CorruptDataError):
        engine._store.get_run(b)
    assert [p.id for p in engine._store.list_projects()] == [pid]
