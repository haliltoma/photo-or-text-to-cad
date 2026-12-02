"""Schema 1/2 files are upgraded safely: backed up once, rewritten, never half-converted."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cadai_core.contracts import SCHEMA_VERSION, RunStatus
from cadai_core.line.engine import Engine
from cadai_core.line.fakes import build_line
from cadai_core.store import ProjectStore, SchemaVersionError


def stamp(path: Path, version: int) -> bytes:
    data = json.loads(path.read_text())
    data["schema_version"] = version
    raw = json.dumps(data, indent=2).encode()
    path.write_bytes(raw)
    return raw


@pytest.mark.parametrize("old", [1, 2])
def test_an_old_file_is_backed_up_once_then_rewritten_at_the_current_version(
    store: ProjectStore, old: int
) -> None:
    project = store.create_project("old")
    run = store.create_run(project.id)
    run_path = store.run_dir(run.id) / "run.json"
    project_path = store.root / "projects" / project.id / "project.json"
    run_raw, project_raw = stamp(run_path, old), stamp(project_path, old)

    reopened = ProjectStore(store.root)
    assert json.loads(run_path.read_text())["schema_version"] == SCHEMA_VERSION  # on disk now
    assert json.loads(project_path.read_text())["schema_version"] == SCHEMA_VERSION
    assert (run_path.parent / f"run.json.v{old}.bak").read_bytes() == run_raw
    assert (project_path.parent / f"project.json.v{old}.bak").read_bytes() == project_raw
    assert reopened.get_run(run.id) == run

    ProjectStore(store.root)  # a second open leaves the backup alone
    assert (run_path.parent / f"run.json.v{old}.bak").read_bytes() == run_raw


def test_a_current_file_gets_no_backup(store: ProjectStore) -> None:
    run = store.create_run(store.create_project("now").id)
    ProjectStore(store.root)
    assert list(store.run_dir(run.id).glob("*.bak")) == []


def test_an_old_run_in_the_middle_of_its_life_still_advances_and_keeps_its_history(
    store: ProjectStore, clock
) -> None:
    engine = Engine(store, build_line(), clock=clock)
    run = engine.create_run(store.create_project("old").id)
    engine.advance(run.id)
    stamp(store.run_dir(run.id) / "run.json", 1)
    log_before = (store.run_dir(run.id) / "events.jsonl").read_bytes()

    reopened = Engine(ProjectStore(store.root, clock=clock), build_line(), clock=clock)
    assert reopened.get(run.id).status is RunStatus.COMPLETED
    assert (store.run_dir(run.id) / "events.jsonl").read_bytes() == log_before  # log untouched
    assert reopened.rerun_from(run.id, build_line and next(iter(reopened.get(run.id).stations)).id
                               ).status is RunStatus.COMPLETED


def test_a_newer_file_is_refused_before_validation_and_left_untouched(
    store: ProjectStore,
) -> None:
    run = store.create_run(store.create_project("new").id)
    path = store.run_dir(run.id) / "run.json"
    data = json.loads(path.read_text())
    data["schema_version"] = SCHEMA_VERSION + 1
    data["new_field"] = True  # would fail validation if that came first
    raw = json.dumps(data).encode()
    path.write_bytes(raw)
    with pytest.raises(SchemaVersionError, match="Update cadai-maker"):
        ProjectStore(store.root).get_run(run.id)
    assert path.read_bytes() == raw
    assert list(path.parent.glob("*.bak")) == []


@pytest.mark.parametrize("bad", ['"x"', "0", "-1", "true", "null"])
def test_an_invalid_schema_version_is_unreadable_not_guessed(store: ProjectStore, bad: str) -> None:
    run = store.create_run(store.create_project("x").id)
    path = store.run_dir(run.id) / "run.json"
    data = json.loads(path.read_text())
    path.write_text(json.dumps(data).replace(f'"schema_version": {SCHEMA_VERSION}',
                                             f'"schema_version": {bad}'))
    reopened = ProjectStore(store.root)
    assert [i.id for i in reopened.corrupt_items()] == [run.id]
