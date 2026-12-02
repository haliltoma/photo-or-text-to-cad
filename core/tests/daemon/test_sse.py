"""SSE over a real socket: ordering, replay, many clients, cleanup, and a free event loop."""

from __future__ import annotations

import asyncio
import json
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import httpx
import pytest

from cadai_core.contracts import StationId
from cadai_core.daemon import hub as hub_module
from cadai_core.daemon.hub import EventHub
from cadai_core.line.fakes import fail

from .conftest import Live

S = StationId
Msg = dict[str, Any]


def parse(lines: Iterator[str]) -> Iterator[Msg]:
    block: Msg = {}
    for line in lines:
        if line == "":
            if block:
                yield block
            block = {}
        elif line.startswith(":"):
            yield {"comment": line}
        else:
            key, _, value = line.partition(": ")
            block[key] = value


@contextmanager
def open_sse(live: Live, rid: str, **kwargs: Any) -> Iterator[Iterator[Msg]]:
    timeout = httpx.Timeout(10.0)
    with live.client.stream("GET", f"/v1/runs/{rid}/events", timeout=timeout, **kwargs) as resp:
        assert resp.status_code == 200, resp.read()
        assert resp.headers["content-type"].startswith("text/event-stream")
        yield parse(resp.iter_lines())


def events_of(msgs: list[Msg]) -> list[Msg]:
    return [m for m in msgs if "id" in m]


def collect(stream: Iterator[Msg], stop: Callable[[Msg], bool]) -> list[Msg]:
    out = []
    for msg in stream:
        out.append(msg)
        if stop(msg):
            break
    return out


def completed(msg: Msg) -> bool:
    if msg.get("event") != "run_status":
        return False
    return json.loads(msg["data"])["payload"]["status"] in ("completed", "halted", "cancelled")


def seqs(msgs: list[Msg]) -> list[int]:
    return [int(m["id"]) for m in events_of(msgs)]


def persisted(live: Live, rid: str) -> list[int]:
    return [e.seq for e in live.rig.engine.events(rid)]


def new_run(live: Live) -> str:
    pid = live.client.post("/v1/projects", json={"name": "p"}).json()["id"]
    return live.client.post(f"/v1/projects/{pid}/runs").json()["id"]


def wait_subscribers(live: Live, expected: int, timeout: float = 5.0) -> None:
    hub = live.rig.app.state.daemon.hub
    deadline = time.monotonic() + timeout
    while hub.subscriber_count != expected:
        assert time.monotonic() < deadline, f"{hub.subscriber_count} subscribers, want {expected}"
        time.sleep(0.01)


# ----------------------------------------------------------------------- live stream


def test_live_stream_is_ordered_and_matches_the_log(live: Callable[..., Live]) -> None:
    lv = live()
    rid = new_run(lv)
    with open_sse(lv, rid) as stream:
        assert next(stream) == {"comment": ": open"}
        lv.client.post(f"/v1/runs/{rid}/advance")
        got = collect(stream, completed)
    ids = seqs(got)
    assert ids == sorted(set(ids)) and ids[0] == 1  # includes run_created via replay
    assert ids == list(range(1, len(ids) + 1))
    assert ids == persisted(lv, rid)
    first = events_of(got)[0]
    assert first["event"] == "run_created"
    for msg in events_of(got):
        body = json.loads(msg["data"])
        assert body["seq"] == int(msg["id"]) and body["type"] == msg["event"]
        assert body["run_id"] == rid
    types = [m["event"] for m in events_of(got)]
    assert types.count("station_started") == 11 and types.count("station_finished") == 11
    assert types[-1] == "run_status"


@pytest.mark.parametrize("how", ["header", "query"])
def test_resume_replays_exactly_the_missing_events(live: Callable[..., Live], how: str) -> None:
    lv = live()
    rid = new_run(lv)
    lv.client.post(f"/v1/runs/{rid}/advance")
    deadline = time.monotonic() + 5
    while lv.client.get(f"/v1/runs/{rid}").json()["status"] != "completed":
        assert time.monotonic() < deadline
        time.sleep(0.01)
    all_ids = persisted(lv, rid)
    cut = 7
    kwargs = ({"headers": {"Last-Event-ID": str(cut)}} if how == "header"
              else {"params": {"after": cut}})
    with open_sse(lv, rid, **kwargs) as stream:
        assert next(stream) == {"comment": ": open"}
        got = collect(stream, lambda m: m.get("id") == str(all_ids[-1]))
    assert seqs(got) == [i for i in all_ids if i > cut]


def test_last_event_id_beyond_the_log_replays_nothing_then_goes_live(
    live: Callable[..., Live],
) -> None:
    lv = live()
    rid = new_run(lv)
    with open_sse(lv, rid, headers={"Last-Event-ID": "999"}) as stream:
        next(stream)
        lv.client.post(f"/v1/runs/{rid}/advance")
        time.sleep(0.3)
    wait_subscribers(lv, 0)


@pytest.mark.parametrize("cut", [1, 2, 5, 12, 20])
def test_reconnect_during_a_live_run_has_no_gaps_and_no_duplicates(
    live: Callable[..., Live], cut: int
) -> None:
    lv = live(delay=0.02)
    rid = new_run(lv)
    lv.client.post(f"/v1/runs/{rid}/advance")
    with open_sse(lv, rid) as stream:
        first = collect(stream, lambda m: m.get("id") == str(cut))
    last = seqs(first)[-1]
    with open_sse(lv, rid, headers={"Last-Event-ID": str(last)}) as stream:
        second = collect(stream, completed)
    combined = seqs(first) + seqs(second)
    assert combined == list(range(1, len(combined) + 1))
    assert combined == persisted(lv, rid)


def test_reconnect_after_halt_retry_and_more_streams_stay_consistent(
    live: Callable[..., Live],
) -> None:
    lv = live({S.BUILD: [fail()]})
    rid = new_run(lv)
    lv.client.post(f"/v1/runs/{rid}/advance")
    with open_sse(lv, rid) as stream:
        first = collect(stream, completed)
    assert json.loads(first[-1]["data"])["payload"]["status"] == "halted"
    deadline = time.monotonic() + 5
    while lv.rig.app.state.daemon.worker.is_busy(rid):
        assert time.monotonic() < deadline
        time.sleep(0.01)
    with open_sse(lv, rid, headers={"Last-Event-ID": str(seqs(first)[-1])}) as stream:
        next(stream)
        lv.client.post(f"/v1/runs/{rid}/retry")  # fails again: halts again
        second = collect(stream, completed)
    assert seqs(first) + seqs(second) == persisted(lv, rid)


def test_many_clients_get_the_same_stream(live: Callable[..., Live]) -> None:
    lv = live(delay=0.01)
    rid = new_run(lv)
    results: dict[int, list[int]] = {}
    errors: list[BaseException] = []
    connected = threading.Barrier(5)

    def client(n: int) -> None:
        try:
            with httpx.Client(base_url=str(lv.client.base_url), headers=lv.client.headers,
                              timeout=10) as c, c.stream("GET", f"/v1/runs/{rid}/events") as r:
                stream = parse(r.iter_lines())
                next(stream)
                connected.wait(5)
                results[n] = seqs(collect(stream, completed))
        except BaseException as exc:  # noqa: BLE001 - reported below
            errors.append(exc)
            connected.abort()

    threads = [threading.Thread(target=client, args=(n,)) for n in range(4)]
    for t in threads:
        t.start()
    connected.wait(5)
    lv.client.post(f"/v1/runs/{rid}/advance")
    for t in threads:
        t.join(15)
    assert not errors, errors
    expected = persisted(lv, rid)
    assert len(results) == 4 and all(v == expected for v in results.values())
    wait_subscribers(lv, 0)


# ----------------------------------------------------------------------- cleanup


def test_subscribers_return_to_zero_when_clients_disconnect(live: Callable[..., Live]) -> None:
    lv = live()
    rid = new_run(lv)
    wait_subscribers(lv, 0)
    clients = [httpx.Client(base_url=str(lv.client.base_url), headers=lv.client.headers,
                            timeout=10) for _ in range(3)]
    responses, parsers = [], []
    for c in clients:
        cm = c.stream("GET", f"/v1/runs/{rid}/events")
        resp = cm.__enter__()
        parsers.append(parse(resp.iter_lines()))  # keep alive: closing it closes the stream
        next(parsers[-1])
        responses.append(cm)
    wait_subscribers(lv, 3)
    for cm, c in zip(responses, clients, strict=True):  # abrupt close while idle
        cm.__exit__(None, None, None)
        c.close()
    wait_subscribers(lv, 0)
    # The engine side too: only the hub's own sink is left.
    assert len(lv.rig.engine._sinks) == 1


def test_disconnect_during_a_busy_run_does_not_leak_or_break_the_run(
    live: Callable[..., Live],
) -> None:
    lv = live(delay=0.02)
    rid = new_run(lv)
    with open_sse(lv, rid) as stream:
        lv.client.post(f"/v1/runs/{rid}/advance")
        collect(stream, lambda m: m.get("id") == "5")
    wait_subscribers(lv, 0)
    deadline = time.monotonic() + 10
    while lv.client.get(f"/v1/runs/{rid}").json()["status"] != "completed":
        assert time.monotonic() < deadline
        time.sleep(0.02)


def test_ping_comments_keep_an_idle_stream_alive(live: Callable[..., Live]) -> None:
    lv = live(ping_interval=0.05)
    rid = new_run(lv)
    with open_sse(lv, rid) as stream:
        got = collect(stream, lambda m: m.get("comment") == ": ping")
        got += collect(stream, lambda m: m.get("comment") == ": ping")
    assert [m for m in got if "comment" in m].count({"comment": ": ping"}) == 2
    assert events_of(got)[0]["event"] == "run_created"


def test_shutdown_ends_open_streams(live: Callable[..., Live]) -> None:
    lv = live()
    rid = new_run(lv)
    with open_sse(lv, rid) as stream:
        next(stream)
        lv.rig.app.state.daemon.hub.close()
        rest = list(stream)  # the stream must terminate by itself
    assert all(m.get("event") == "run_created" or "comment" in m for m in rest)


def test_stream_request_errors(live: Callable[..., Live]) -> None:
    lv = live()
    rid = new_run(lv)
    for headers, params in [({"Last-Event-ID": "abc"}, {}), ({"Last-Event-ID": "-1"}, {}),
                            ({}, {"after": "x"}), ({"Last-Event-ID": "1.5"}, {})]:
        r = lv.client.get(f"/v1/runs/{rid}/events", headers=headers, params=params)
        assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_request"
    assert lv.client.get(f"/v1/runs/r_{'0' * 24}/events").status_code == 404
    anon = httpx.get(f"{lv.url}/v1/runs/{rid}/events")
    assert anon.status_code == 401
    bad_origin = lv.client.get(f"/v1/runs/{rid}/events", headers={"Origin": "null"})
    assert bad_origin.status_code == 403
    wait_subscribers(lv, 0)


def test_last_event_id_header_wins_over_the_query(live: Callable[..., Live]) -> None:
    lv = live()
    rid = new_run(lv)
    lv.client.post(f"/v1/runs/{rid}/advance")
    time.sleep(0.5)
    ids = persisted(lv, rid)
    with open_sse(lv, rid, headers={"Last-Event-ID": str(ids[-2])},
                  params={"after": 0}) as stream:
        got = collect(stream, lambda m: m.get("id") == str(ids[-1]))
    assert seqs(got) == [ids[-1]]


# ----------------------------------------------------------------------- the event loop


def test_health_answers_fast_while_a_slow_station_runs(live: Callable[..., Live]) -> None:
    lv = live(delay=1.0)  # every station sleeps a second on the worker thread
    rid = new_run(lv)
    assert lv.client.post(f"/v1/runs/{rid}/advance").status_code == 202
    time.sleep(0.2)  # a station is mid-sleep now
    latencies = []
    for _ in range(30):
        start = time.perf_counter()
        resp = lv.client.get("/v1/health")
        latencies.append(time.perf_counter() - start)
        assert resp.status_code == 200
        time.sleep(0.02)
    summary = lv.client.get(f"/v1/runs/{rid}/summary").json()
    assert summary["status"] == "running"  # the work really was in flight
    assert max(latencies) < 0.1, latencies
    lv.client.post(f"/v1/runs/{rid}/cancel")


def test_a_slow_cancel_does_not_stall_other_requests(live: Callable[..., Live]) -> None:
    lv = live(delay=0.8)
    rid = new_run(lv)
    lv.client.post(f"/v1/runs/{rid}/advance")
    time.sleep(0.1)
    canceller = threading.Thread(
        target=lambda: lv.client.post(f"/v1/runs/{rid}/cancel", timeout=10))
    canceller.start()
    time.sleep(0.1)
    start = time.perf_counter()
    assert lv.client.get("/v1/health").status_code == 200
    assert time.perf_counter() - start < 0.1
    canceller.join(10)


# ----------------------------------------------------------------------- hub unit


def test_a_consumer_that_falls_too_far_behind_is_cut_off(monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import UTC, datetime

    from cadai_core.contracts import Event, EventType

    monkeypatch.setattr(hub_module, "QUEUE_LIMIT", 3)
    sinks: list[Callable[[Event], None]] = []
    hub = EventHub(lambda sink: (sinks.append(sink), lambda: sinks.remove(sink))[1])

    async def scenario() -> None:
        sub = hub.subscribe("r_x")
        for seq in range(1, 8):
            sinks[0](Event(seq=seq, run_id="r_x", type=EventType.STATION_PROGRESS,
                           at=datetime.now(UTC)))
        await asyncio.sleep(0.05)
        assert sub.overflowed and hub.subscriber_count == 0
        items = [sub.queue.get_nowait() for _ in range(sub.queue.qsize())]
        assert hub_module.Subscription.is_closed(items[-1])
        assert [i.seq for i in items[:-1]] == [1, 2, 3]
        hub.close()
        assert sinks == []

    asyncio.run(scenario())
