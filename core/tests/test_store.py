"""ProjectStore: layout, atomic writes, event log, artifact registration."""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from cadai_core.contracts import (
    SCHEMA_VERSION,
    STATION_ORDER,
    ArtifactKind,
    Event,
    EventType,
    RunStatus,
    StationId,
)
from cadai_core.line.engine import Engine
from cadai_core.line.fakes import build_line
from cadai_core.store import NotFoundError, ProjectStore, SchemaVersionError, UnsafePathError

NOW = datetime(2026, 12, 1, tzinfo=UTC)
ID_RE = re.compile(r"^[a-z]_[0-9a-f]{24}$")


def ev(run_id: str, seq: int) -> Event:
    return Event(seq=seq, run_id=run_id, type=EventType.RUN_STATUS, at=NOW, payload={"n": seq})


def test_project_and_run_roundtrip_across_reopen(store: ProjectStore) -> None:
    project = store.create_project("bracket")
    run = store.create_run(project.id)

    reopened = ProjectStore(store.root)
    assert reopened.get_project(project.id).name == "bracket"
    assert reopened.get_project(project.id).run_ids == (run.id,)
    assert reopened.get_run(run.id) == run
    assert [p.id for p in reopened.list_projects()] == [project.id]
    assert reopened.list_run_ids(project.id) == (run.id,)


def test_disk_layout(store: ProjectStore) -> None:
    project = store.create_project("x")
    run = store.create_run(project.id)
    assert (store.root / "projects" / project.id / "project.json").is_file()
    assert (store.root / "projects" / project.id / "runs" / run.id / "run.json").is_file()
    d = store.attempt_dir(run.id, StationId.BUILD, 2)
    expected = store.run_dir(run.id) / "stations" / "03-build" / "attempt-2"
    assert d == expected
    assert d.is_dir()
    assert list(d.iterdir()) == []
    assert len(STATION_ORDER) == 11


def test_ids_are_unpredictable_and_filename_safe(store: ProjectStore) -> None:
    ids = {store.create_project(f"p{i}").id for i in range(100)}
    assert len(ids) == 100
    assert all(ID_RE.match(i) for i in ids)


@pytest.mark.parametrize("bad", ["../x", "r_../..", "", "/etc", "r_ABC", "p_" + "0" * 24])
def test_malicious_or_unknown_ids_rejected(store: ProjectStore, bad: str) -> None:
    with pytest.raises((NotFoundError, UnsafePathError)):
        store.get_run(bad)
    with pytest.raises((NotFoundError, UnsafePathError)):
        store.get_project(bad)


def test_stray_partial_temp_file_does_not_corrupt_run(store: ProjectStore) -> None:
    run = store.create_run(store.create_project("x").id)
    (store.run_dir(run.id) / ".run.json.abc123.tmp").write_text('{"id": "r_half')
    assert store.get_run(run.id) == run
    store.save_run(run.model_copy(update={"revision": 5}))
    assert ProjectStore(store.root).get_run(run.id).revision == 5


def test_failed_replace_keeps_old_run_and_cleans_temp(
    store: ProjectStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = store.create_run(store.create_project("x").id)

    def boom(src: str, dst: str) -> None:
        raise OSError("disk gone")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        store.save_run(run.model_copy(update={"revision": 9}))
    monkeypatch.undo()

    assert store.get_run(run.id) == run
    assert [p.name for p in store.run_dir(run.id).glob(".*tmp")] == []


def test_event_log_order_after_seq_and_fsync(
    store: ProjectStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = store.create_run(store.create_project("x").id)
    synced: list[int] = []
    real = os.fsync
    monkeypatch.setattr(os, "fsync", lambda fd: (synced.append(fd), real(fd))[1])
    store.append_events(run.id, [ev(run.id, 1), ev(run.id, 2)])
    store.append_events(run.id, [ev(run.id, 3)])
    monkeypatch.undo()
    assert synced, "event append must fsync"

    assert [e.seq for e in store.read_events(run.id)] == [1, 2, 3]
    assert [e.seq for e in store.read_events(run.id, after_seq=2)] == [3]
    assert store.last_event_seq(run.id) == 3
    lines = (store.run_dir(run.id) / "events.jsonl").read_text().splitlines()
    assert len(lines) == 3


def test_event_log_rejects_non_increasing_seq(store: ProjectStore) -> None:
    run = store.create_run(store.create_project("x").id)
    store.append_events(run.id, [ev(run.id, 1)])
    with pytest.raises(ValueError):
        store.append_events(run.id, [ev(run.id, 1)])


def test_torn_last_line_is_ignored_and_repaired(store: ProjectStore) -> None:
    run = store.create_run(store.create_project("x").id)
    store.append_events(run.id, [ev(run.id, 1)])
    path = store.run_dir(run.id) / "events.jsonl"
    with path.open("ab") as f:
        f.write(b'{"seq": 2, "run_id": "r_tor')
    assert [e.seq for e in store.read_events(run.id)] == [1]
    store.append_events(run.id, [ev(run.id, 2)])
    assert [e.seq for e in ProjectStore(store.root).read_events(run.id)] == [1, 2]


def make_file(store: ProjectStore, run_id: str, name: str, data: bytes = b"hello") -> Path:
    d = store.attempt_dir(run_id, StationId.BUILD, 1)
    p = d / name
    p.write_bytes(data)
    return p


def test_register_artifact_hashes_and_uses_relative_posix_path(store: ProjectStore) -> None:
    run = store.create_run(store.create_project("x").id)
    p = make_file(store, run.id, "part.step", b"hello")
    art = store.register_artifact(run.id, p, ArtifactKind.STEP, StationId.BUILD, 1)
    assert art.sha256 == "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"
    assert art.size_bytes == 5
    assert art.path == "stations/03-build/attempt-1/part.step"
    assert store.artifact_path(run.id, art) == p.resolve()
    assert ProjectStore(store.root).get_artifacts(run.id) == {art.id: art}


def test_register_artifact_accepts_run_relative_path(store: ProjectStore) -> None:
    run = store.create_run(store.create_project("x").id)
    make_file(store, run.id, "a.txt")
    art = store.register_artifact(
        run.id, "stations/03-build/attempt-1/a.txt", ArtifactKind.LOG, StationId.BUILD, 1
    )
    assert art.path == "stations/03-build/attempt-1/a.txt"


def test_register_artifact_rejects_paths_outside_run(store: ProjectStore, tmp_path: Path) -> None:
    run = store.create_run(store.create_project("x").id)
    other = store.create_run(store.create_project("y").id)
    outside = tmp_path / "secret.txt"
    outside.write_text("s")
    foreign = make_file(store, other.id, "f.txt")
    link = store.attempt_dir(run.id, StationId.BUILD, 1) / "link.txt"
    link.symlink_to(outside)

    def reg(p: Path | str) -> None:
        store.register_artifact(run.id, p, ArtifactKind.LOG, StationId.BUILD, 1)

    for bad in (outside, foreign, "../../../../secret.txt", "stations/../../x", link, "/etc/hosts"):
        with pytest.raises(UnsafePathError):
            reg(bad)
    with pytest.raises(UnsafePathError):
        reg(store.run_dir(run.id))  # a directory, not a file
    assert store.get_artifacts(run.id) == {}


def test_answers_merge_and_persist(store: ProjectStore) -> None:
    run = store.create_run(store.create_project("x").id)
    assert store.load_answers(run.id) == {}
    store.merge_answers(run.id, {"a": "1"})
    store.merge_answers(run.id, {"b": "2", "a": "3"})
    assert ProjectStore(store.root).load_answers(run.id) == {"a": "3", "b": "2"}


def test_open_repairs_project_run_index(store: ProjectStore) -> None:
    project = store.create_project("x")
    run = store.create_run(project.id)
    pj = store.root / "projects" / project.id / "project.json"
    pj.write_text(project.model_dump_json())  # run_ids lost, as after a crash
    reopened = ProjectStore(store.root)
    assert reopened.get_project(project.id).run_ids == (run.id,)


def stamp(path: Path, version: int) -> None:
    data = json.loads(path.read_text())
    data["schema_version"] = version
    path.write_text(json.dumps(data))


def test_a_schema_v1_run_and_project_are_upgraded_in_memory_and_stay_usable(
    store: ProjectStore,
) -> None:
    project = store.create_project("old")
    run = store.create_run(project.id)
    stamp(store.run_dir(run.id) / "run.json", 1)
    stamp(store.root / "projects" / project.id / "project.json", 1)

    reopened = ProjectStore(store.root)
    assert reopened.get_run(run.id).schema_version == SCHEMA_VERSION
    assert reopened.get_project(project.id).schema_version == SCHEMA_VERSION
    assert reopened.get_run(run.id) == run

    engine = Engine(reopened, build_line())
    assert engine.advance(run.id).status is RunStatus.COMPLETED
    on_disk = json.loads((reopened.run_dir(run.id) / "run.json").read_text())
    assert on_disk["schema_version"] == SCHEMA_VERSION  # the next save persisted the upgrade


def test_a_run_from_a_newer_schema_is_refused_with_a_clear_error(store: ProjectStore) -> None:
    run = store.create_run(store.create_project("new").id)
    stamp(store.run_dir(run.id) / "run.json", SCHEMA_VERSION + 1)
    with pytest.raises(SchemaVersionError, match="Update cadai-maker"):
        ProjectStore(store.root).get_run(run.id)
