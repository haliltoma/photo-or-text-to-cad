# ruff: noqa: F811
"""``GET /v1/clients`` and the idle-exit guard (core/API.md, "Clients" and ``--idle-exit``)."""

from __future__ import annotations

import subprocess
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import httpx

from cadai_core.daemon.activity import Activity, IdleGuard

from .conftest import Rig
from .test_process import Daemon, new_run, run_to, spawn  # noqa: F401  (spawn is a fixture)

MCP = {"X-Cadai-Client": "mcp"}


# ----------------------------------------------------------------------- the endpoint


def test_no_client_is_reported_until_an_mcp_request_arrives(rig: Rig) -> None:
    assert rig.client.get("/v1/clients").json() == {"clients": []}
    rig.client.get("/v1/projects")  # an ordinary request (the UI) is not an MCP client
    assert rig.client.get("/v1/clients").json() == {"clients": []}
    rig.client.get("/v1/projects", headers=MCP)
    clients = rig.client.get("/v1/clients").json()["clients"]
    assert [c["kind"] for c in clients] == ["mcp"] and clients[0]["connected"] is True
    assert datetime.fromisoformat(clients[0]["last_seen_at"]).tzinfo is not None


def test_the_header_counts_only_with_a_valid_token_and_a_known_kind(rig: Rig) -> None:
    rig.anon(**MCP).get("/v1/health")
    rig.anon(**MCP).get("/v1/projects")  # 401
    rig.client.get("/v1/projects", headers={"X-Cadai-Client": "browser"})
    assert rig.client.get("/v1/clients").json() == {"clients": []}


def test_clients_needs_the_token_and_leaks_no_secret(rig: Rig) -> None:
    assert rig.anon().get("/v1/clients").status_code == 401
    rig.client.get("/v1/projects", headers=MCP)
    body = rig.client.get("/v1/clients").text
    assert "Bearer" not in body and "token" not in body.lower()


def test_a_client_stops_being_connected_after_the_ttl() -> None:
    now = [100.0]
    activity = Activity(
        client_ttl=20, clock=lambda: now[0], wall=lambda: datetime(2030, 1, 1, tzinfo=UTC)
    )
    activity.record("mcp", True)
    now[0] += 19
    assert activity.clients()[0]["connected"] is True
    now[0] += 2
    gone = activity.clients()[0]
    assert gone["connected"] is False
    assert gone["last_seen_at"] == "2029-12-31T23:59:39+00:00"  # 21 s before "now"
    activity.record("mcp", True)
    assert activity.clients()[0]["connected"] is True


# ----------------------------------------------------------------------- the idle guard


def _guard(busy: list[bool], has_parent: bool = False) -> tuple[IdleGuard, Activity, list[float]]:
    now = [0.0]
    activity = Activity(clock=lambda: now[0])
    guard = IdleGuard(10, activity, lambda: busy[0], has_parent=has_parent, clock=lambda: now[0])
    return guard, activity, now


def test_idle_guard_exits_only_after_the_idle_time() -> None:
    guard, _, now = _guard([False])
    now[0] = 9.9
    assert guard.tick() is False
    now[0] = 10.0
    assert guard.tick() is True


def test_requests_and_running_work_restart_the_clock() -> None:
    busy = [False]
    guard, activity, now = _guard(busy)
    now[0] = 8
    activity.record(None, False)  # a health poll is activity too
    now[0] = 17
    assert guard.tick() is False
    now[0] = 18
    assert guard.tick() is True
    busy[0] = True  # a job or an open event stream
    now[0] = 500
    assert guard.tick() is False
    busy[0] = False
    now[0] = 509
    assert guard.tick() is False
    now[0] = 510
    assert guard.tick() is True


def test_a_living_parent_keeps_the_daemon_and_its_leaving_starts_the_clock() -> None:
    guard, _, now = _guard([False], has_parent=True)
    now[0] = 1000
    assert guard.tick() is False
    guard.parent_gone()
    now[0] = 1009
    assert guard.tick() is False
    now[0] = 1010
    assert guard.tick() is True


# ----------------------------------------------------------------------- the real process


def test_idle_exit_stops_an_unused_daemon_and_removes_the_gate(
    spawn: Callable[..., Daemon],
) -> None:
    d = spawn("--demo-stations", "--idle-exit", "1")
    assert d.wait_exit(15) == 0
    assert not d.gate.exists()


def test_a_running_job_or_a_request_keeps_the_daemon_alive(
    spawn: Callable[..., Daemon],
) -> None:
    d = spawn("--demo-stations", "--demo-delay", "0.6", "--idle-exit", "2")
    c = d.client
    rid = new_run(c)
    c.post(f"/v1/runs/{rid}/inputs", json={"kind": "text", "text": "a bracket"})
    assert c.post(f"/v1/runs/{rid}/advance").status_code == 202
    run_to(c, rid, {"completed"})  # about 6.6 s of work, far beyond the idle time
    assert d.proc.poll() is None
    assert d.wait_exit(15) == 0  # then it idles out


def test_an_open_event_stream_keeps_the_daemon_alive(spawn: Callable[..., Daemon]) -> None:
    d = spawn("--demo-stations", "--idle-exit", "1")
    rid = new_run(d.client)
    with d.client.stream("GET", f"/v1/runs/{rid}/events") as stream:
        assert stream.status_code == 200
        time.sleep(3)
        assert d.proc.poll() is None
    assert d.wait_exit(15) == 0


def test_parent_watch_with_idle_exit_outlives_the_parent_while_a_stream_is_open(
    spawn: Callable[..., Daemon],
) -> None:
    d = spawn("--demo-stations", "--parent-watch", "--idle-exit", "1")
    rid = new_run(d.client)
    assert d.proc.stdin is not None
    with d.client.stream("GET", f"/v1/runs/{rid}/events") as stream:
        assert stream.status_code == 200
        d.proc.stdin.close()  # the UI quit, but another client is still connected
        time.sleep(3)
        assert d.proc.poll() is None
        assert httpx.get(f"http://127.0.0.1:{d.info['port']}/v1/health").status_code == 200
    assert d.wait_exit(15) == 0
    assert not d.gate.exists()


def test_parent_watch_with_idle_exit_waits_for_the_idle_time_not_forever(
    spawn: Callable[..., Daemon],
) -> None:
    d = spawn("--demo-stations", "--parent-watch", "--idle-exit", "2")
    assert d.proc.stdin is not None
    d.proc.stdin.close()
    time.sleep(0.8)
    assert d.proc.poll() is None  # not an immediate stop
    assert d.wait_exit(15) == 0


def test_an_idle_exit_of_zero_is_rejected(tmp_path: Path) -> None:
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "cadai_core.daemon",
            "--data-dir",
            str(tmp_path / "d"),
            "--idle-exit",
            "0",
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 2 and proc.stdout == ""


# ----------------------------------------------------------------------- the client's name


def test_the_clients_row_carries_the_name_and_version_the_client_gave(rig: Rig) -> None:
    rig.client.get(
        "/v1/projects",
        headers={**MCP, "X-Cadai-Client-Name": "claude-code", "X-Cadai-Client-Version": "2.1.0"},
    )
    row = rig.client.get("/v1/clients").json()["clients"][0]
    assert row["kind"] == "mcp" and row["name"] == "Claude Code" and row["version"] == "2.1.0"
    # a request without a name keeps the last one; an unknown name is shown as it is
    rig.client.get("/v1/projects", headers=MCP)
    assert rig.client.get("/v1/clients").json()["clients"][0]["name"] == "Claude Code"
    rig.client.get("/v1/projects", headers={**MCP, "X-Cadai-Client-Name": "my-agent"})
    row = rig.client.get("/v1/clients").json()["clients"][0]
    assert row["name"] == "my-agent" and "version" not in row


def test_the_name_needs_a_valid_token_and_is_cleaned(rig: Rig) -> None:
    rig.anon(**MCP, **{"X-Cadai-Client-Name": "evil"}).get("/v1/projects")  # 401: no token
    assert rig.client.get("/v1/clients").json() == {"clients": []}
    long_name = "a" * 200
    rig.client.get("/v1/projects", headers={**MCP, "X-Cadai-Client-Name": long_name})
    row = rig.client.get("/v1/clients").json()["clients"][0]
    assert row["name"] == "a" * 64
    rig.client.get("/v1/projects", headers={**MCP, "X-Cadai-Client-Name": "\t \x7f "})
    assert rig.client.get("/v1/clients").json()["clients"][0]["name"] == "a" * 64  # nothing usable


def test_client_text_is_printable_only_and_never_longer_than_64() -> None:
    from cadai_core.daemon.activity import clean_client_text, human_client_name

    assert clean_client_text("co\x00de\r\nx") == "codex"
    assert clean_client_text("\x1b[31m") == "[31m"  # the escape byte goes; the rest is just text
    assert clean_client_text("   ") is None and clean_client_text(None) is None
    assert len(clean_client_text("x" * 500) or "") == 64
    assert human_client_name("Codex") == "Codex" and human_client_name("codex") == "Codex"
    assert human_client_name("claude-code") == "Claude Code"
    assert human_client_name("Some Tool") == "Some Tool"
