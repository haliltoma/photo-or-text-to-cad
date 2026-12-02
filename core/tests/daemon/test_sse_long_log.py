"""Finding B over a real socket: the daemon replays a 50k-event log (SSE and ``wait``) without
loading it."""

from __future__ import annotations

import time
import tracemalloc
from pathlib import Path

import pytest

from tests.test_event_log_stream import N, long_log


@pytest.fixture(scope="module")
def long_run(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str]:
    root = tmp_path_factory.mktemp("long") / "data"
    run_id, _ = long_log(root)
    return root, run_id


def test_the_sse_replay_of_a_long_log_does_not_load_it(live, long_run) -> None:
    """Over a real socket: the daemon replays the tail of a 50k-event log (same as ``wait``)."""
    root, rid = long_run
    lv = live(data_dir=root)
    tracemalloc.start()
    try:
        started = time.perf_counter()
        seen: list[int] = []
        url = f"/v1/runs/{rid}/events"
        with lv.client.stream("GET", url, params={"after": N - 10}) as resp:
            assert resp.status_code == 200
            for line in resp.iter_lines():
                if line.startswith("id: "):
                    seen.append(int(line[4:]))
                    if seen[-1] == N:
                        break
        elapsed = time.perf_counter() - started
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    print(f"\nSSE replay after={N - 10}: peak {peak / 2**20:.2f} MiB, {elapsed:.2f} s")
    assert seen == list(range(N - 9, N + 1))
    assert peak < 8 * 2**20
    assert elapsed < 2


def test_the_sse_replay_of_a_whole_long_log_streams_in_order(live, long_run) -> None:
    root, rid = long_run
    lv = live(data_dir=root)
    tracemalloc.start()
    try:
        last = 0
        with lv.client.stream("GET", f"/v1/runs/{rid}/events") as resp:
            for line in resp.iter_lines():
                if line.startswith("id: "):
                    seq = int(line[4:])
                    assert seq == last + 1
                    last = seq
                    if seq == N:
                        break
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    print(f"\nSSE full replay: peak {peak / 2**20:.2f} MiB")
    assert last == N and peak < 16 * 2**20
