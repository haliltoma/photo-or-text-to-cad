"""The daemon without ``--demo-stations`` runs the real line; flags select other lines."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

import httpx
import pytest

from cadai_core.contracts import STATION_ORDER
from cadai_core.daemon import __main__ as daemon_main

from .test_process import Daemon, new_run, run_to, spawn  # noqa: F401  (spawn is a fixture)

STANDIN = "tests.stations._y_support:standin_line"


def wait_ready(d: Daemon, timeout: float = 30.0) -> None:
    url = f"http://127.0.0.1:{d.info['port']}/v1/health"
    deadline = time.monotonic() + timeout
    while not httpx.get(url).json()["ready"]:
        assert time.monotonic() < deadline, "daemon never became ready"
        time.sleep(0.05)


def first_stop(d: Daemon) -> dict:
    client = d.client
    rid = new_run(client)
    client.post(f"/v1/runs/{rid}/inputs", json={"kind": "text", "text": "braket 40 mm"})
    client.post(f"/v1/runs/{rid}/advance")
    run_to(client, rid, {"waiting_agent", "halted", "waiting_user", "completed"})
    return client.get(f"/v1/runs/{rid}/summary").json()


def test_without_flags_the_real_line_runs_and_the_ready_flag_covers_its_libraries(
    spawn: Callable[..., Daemon],  # noqa: F811
) -> None:
    pytest.importorskip("cadai_core.stations.analysis")
    d = spawn()
    wait_ready(d)
    summary = first_stop(d)
    assert summary["status"] == "waiting_agent"
    assert summary["blocking"]["station"] == "analysis"
    assert summary["blocking"]["work"][0]["kind"] == "design_brief"
    statuses = {s["id"]: s["status"] for s in summary["stations"]}
    assert statuses["intake"] == "passed" and list(statuses) == [s.value for s in STATION_ORDER]


def test_a_stations_factory_replaces_the_line(spawn: Callable[..., Daemon]) -> None:  # noqa: F811
    d = spawn(f"--stations-factory={STANDIN}")
    summary = first_stop(d)
    assert summary["status"] == "waiting_agent" and summary["blocking"]["station"] == "analysis"
    assert summary["blocking"]["work"][0]["instructions"] == "brief json"  # the stand-in's


def test_a_bad_factory_spec_stops_the_daemon_with_a_clear_message(
    spawn: Callable[..., Daemon],  # noqa: F811
) -> None:
    d = spawn("--stations-factory=nocolon", expect_json=False)
    assert d.wait_exit() != 0
    assert "MODULE:FUNCTION" in d.stderr()


def test_demo_stations_still_win_over_everything_else(spawn: Callable[..., Daemon]) -> None:  # noqa: F811
    d = spawn("--demo-stations", "--demo-delay=0.01", f"--stations-factory={STANDIN}")
    client = d.client
    rid = new_run(client)
    client.post(f"/v1/runs/{rid}/advance")
    assert run_to(client, rid, {"completed", "halted"})["status"] == "completed"


def test_an_incomplete_real_line_keeps_the_daemon_up_and_logs_why(monkeypatch, caplog) -> None:
    from cadai_core import stations

    def broken(*a, **kw):
        raise stations.StationsUnavailable("station 'route' is not available")

    monkeypatch.setattr(stations, "build_real_line", broken)
    args = daemon_main.build_parser().parse_args([])
    with caplog.at_level(logging.ERROR, logger="cadai_core.daemon"):
        assert daemon_main._stations(args) == {}
    assert "the real line is incomplete" in caplog.text and "route" in caplog.text


def test_the_default_line_is_the_real_one() -> None:
    args = daemon_main.build_parser().parse_args([])
    line = daemon_main._stations(args)
    if line:  # empty only while stations 1-3 cannot be imported
        assert list(line) == list(STATION_ORDER)
        assert type(line[STATION_ORDER[3]]).__name__ == "BuildStation"
