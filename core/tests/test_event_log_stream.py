"""Finding B: the event log is read as a stream, not into memory, for replay and ``wait``."""

from __future__ import annotations

import time
import tracemalloc
from datetime import UTC, datetime
from pathlib import Path

import pytest

from cadai_core.contracts import Event, EventType
from cadai_core.line.engine import Engine
from cadai_core.line.fakes import build_line
from cadai_core.store import ProjectStore

N = 50_000
AT = datetime(2026, 12, 1, tzinfo=UTC)


def long_log(root: Path, n: int = N) -> tuple[str, str]:
    """A run whose log holds ``n`` events (written straight to disk, as a long session would)."""
    store = ProjectStore(root)
    engine = Engine(store, build_line())
    run = engine.create_run(store.create_project("long").id)
    first = run.last_event_seq + 1
    with (store.run_dir(run.id) / "events.jsonl").open("ab") as f:
        for seq in range(first, n + 1):
            event = Event(seq=seq, run_id=run.id, type=EventType.STATION_PROGRESS, at=AT,
                          payload={"message": "step " * 8, "fraction": 0.5})
            f.write(event.model_dump_json().encode() + b"\n")
    store.save_run(run.model_copy(update={"last_event_seq": n}))
    return run.id, str(root)


@pytest.fixture(scope="module")
def long_run(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str]:
    root = tmp_path_factory.mktemp("long") / "data"
    run_id, _ = long_log(root)
    return root, run_id


def measure(fn):
    tracemalloc.start()
    started = time.perf_counter()
    try:
        result = fn()
        elapsed = time.perf_counter() - started
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    return result, peak, elapsed


def test_replaying_the_tail_of_a_50k_event_log_stays_small_and_fast(
    long_run: tuple[Path, str],
) -> None:
    root, rid = long_run
    engine = Engine(ProjectStore(root), build_line())
    events, peak, elapsed = measure(lambda: engine.events(rid, N - 10))
    print(f"\nevents(after={N - 10}): {len(events)} events, peak {peak / 2**20:.2f} MiB, "
          f"{elapsed:.3f} s")
    assert [e.seq for e in events] == list(range(N - 9, N + 1))
    assert peak < 2 * 2**20  # reading it all into memory takes ~70 MiB
    assert elapsed < 0.5


def test_streaming_a_whole_long_log_holds_one_event_at_a_time(
    long_run: tuple[Path, str],
) -> None:
    root, rid = long_run
    engine = Engine(ProjectStore(root), build_line())

    def consume() -> int:
        count, last = 0, 0
        for event in engine.iter_events(rid):
            assert event.seq == last + 1
            count, last = count + 1, event.seq
        return count

    count, peak, elapsed = measure(consume)
    print(f"\niter_events(): {count} events, peak {peak / 2**20:.2f} MiB, {elapsed:.2f} s")
    assert count == N
    assert peak < 2 * 2**20
    assert elapsed < 10


def test_iter_events_skips_by_sequence_and_never_serves_uncommitted_events(
    tmp_path: Path,
) -> None:
    root = tmp_path / "data"
    rid, _ = long_log(root, 1000)
    store = ProjectStore(root)
    assert [e.seq for e in store.iter_events(rid, 995)] == [996, 997, 998, 999, 1000]
    assert [e.seq for e in store.iter_events(rid, 995, up_to=997)] == [996, 997]
    assert list(store.iter_events(rid, 1000)) == []
    assert list(store.iter_events(rid, 5000)) == []


def test_a_half_written_last_line_is_not_served_by_the_live_reader(tmp_path: Path) -> None:
    root = tmp_path / "data"
    rid, _ = long_log(root, 20)
    store = ProjectStore(root)
    path = store.run_dir(rid) / "events.jsonl"
    path.write_bytes(path.read_bytes() + b'{"seq": 21, "run_id": "r_x", "ty')  # append in flight
    assert [e.seq for e in store.iter_events(rid, 18)] == [19, 20]


def test_a_damaged_line_in_the_replayed_part_raises_instead_of_being_skipped(
    tmp_path: Path,
) -> None:
    from cadai_core.store import CorruptDataError

    root = tmp_path / "data"
    rid, _ = long_log(root, 50)
    store = ProjectStore(root)
    path = store.run_dir(rid) / "events.jsonl"
    lines = path.read_text().splitlines()
    lines[30] = "{broken"
    path.write_text("\n".join(lines) + "\n")
    with pytest.raises(CorruptDataError):
        list(store.iter_events(rid, 20))
