"""The real daemon as a child process: discovery, single instance, shutdown, recovery."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any

import httpx
import pytest

from cadai_core.daemon._perms import describe_acl, is_owner_only

from .conftest import free_port

STARTUP_TIMEOUT = 30.0


@dataclass
class Daemon:
    proc: subprocess.Popen[str]
    info: dict[str, Any]
    data_dir: Path
    stderr_path: Path
    decision_key: str | None = None
    _clients: list[httpx.Client] = field(default_factory=list)

    @property
    def client(self) -> httpx.Client:
        c = httpx.Client(
            base_url=f"http://127.0.0.1:{self.info['port']}",
            timeout=10,
            headers={"Authorization": f"Bearer {self.info['token']}"},
        )
        self._clients.append(c)
        return c

    @property
    def gate(self) -> Path:
        return self.data_dir / "daemon.json"

    def stderr(self) -> str:
        return self.stderr_path.read_text()

    def wait_exit(self, timeout: float = 10.0) -> int:
        return self.proc.wait(timeout)


def pids_of(proc: subprocess.Popen) -> set[int]:
    """The process and its descendants: on Windows a venv's python.exe is only a launcher that
    starts the interpreter that really runs the daemon (and prints its own pid)."""
    import psutil

    try:
        return {proc.pid, *(c.pid for c in psutil.Process(proc.pid).children(recursive=True))}
    except psutil.Error:
        return {proc.pid}


def stop_signal(proc: subprocess.Popen, sig: int = signal.SIGTERM) -> None:
    """The polite stop request. On Windows ``send_signal(SIGTERM)`` would terminate the process
    hard, so the console Ctrl+Break event (SIGBREAK in the daemon) is the equivalent; the child
    is started in a process group of its own so the event reaches only it."""
    if sys.platform == "win32":
        proc.send_signal(signal.CTRL_BREAK_EVENT)
    else:
        proc.send_signal(sig)


def _spawn(
    data_dir: Path | None, flags: tuple[str, ...], env: dict[str, str] | None, stderr_path: Path
) -> subprocess.Popen[str]:
    cmd = [sys.executable, "-m", "cadai_core.daemon", *flags]
    if data_dir is not None:
        cmd += ["--data-dir", str(data_dir)]
    base = {k: v for k, v in os.environ.items() if not k.startswith("CADAI_")}
    stderr = stderr_path.open("w")
    return subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=stderr,
        text=True,
        env={**base, "PYTHONUNBUFFERED": "1", **(env or {})},
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0,
    )


def _first_line(stdout: IO[str], proc: subprocess.Popen[str]) -> str:
    box: list[str] = []
    t = threading.Thread(target=lambda: box.append(stdout.readline()), daemon=True)
    t.start()
    t.join(STARTUP_TIMEOUT)
    if t.is_alive():
        proc.kill()
        pytest.fail("daemon printed nothing")
    return box[0]


@pytest.fixture
def spawn(tmp_path: Path) -> Iterator[Callable[..., Daemon]]:
    started: list[Daemon] = []
    counter = iter(range(1000))

    def start(
        *flags: str,
        data_dir: Path | None = None,
        env: dict[str, str] | None = None,
        expect_json: bool = True,
        no_data_flag: bool = False,
    ) -> Daemon:
        data_dir = data_dir or (tmp_path / "data")
        path = tmp_path / f"stderr-{next(counter)}.log"
        proc = _spawn(None if no_data_flag else data_dir, flags, env, path)
        assert proc.stdout is not None
        line = _first_line(proc.stdout, proc)
        info = json.loads(line) if expect_json and line else {}
        key = info.pop("decision_key", None)  # only the process that started the daemon gets it
        d = Daemon(proc, info, data_dir, path, decision_key=key)
        started.append(d)
        return d

    yield start
    for d in started:
        if d.proc.poll() is None:
            d.proc.kill()
        d.proc.wait(10)
        for c in d._clients:
            c.close()
        for stream in (d.proc.stdin, d.proc.stdout):
            if stream:
                stream.close()


def run_to(client: httpx.Client, rid: str, states: set[str], timeout: float = 30.0) -> dict:
    deadline = time.monotonic() + timeout
    while True:
        run = client.get(f"/v1/runs/{rid}").json()
        if run["status"] in states:
            return run
        assert time.monotonic() < deadline, f"stuck at {run['status']}"
        time.sleep(0.02)


def new_run(client: httpx.Client) -> str:
    pid = client.post("/v1/projects", json={"name": "proc"}).json()["id"]
    return client.post(f"/v1/projects/{pid}/runs").json()["id"]


# ----------------------------------------------------------------------- startup and gate


def test_startup_prints_one_json_line_and_writes_the_gate_file(
    spawn: Callable[..., Daemon],
) -> None:
    d = spawn("--demo-stations", "--parent-watch")
    assert set(d.info) == {"port", "token", "pid", "version"}
    assert isinstance(d.info["port"], int) and d.info["port"] > 0
    assert len(d.info["token"]) >= 32 and d.info["pid"] in pids_of(d.proc)
    assert json.loads(d.gate.read_text()) == d.info
    assert is_owner_only(d.gate), describe_acl(d.gate)
    assert [p.name for p in d.data_dir.iterdir() if p.name.startswith(".daemon")] == []
    health = httpx.get(f"http://127.0.0.1:{d.info['port']}/v1/health")
    assert health.status_code == 200 and health.json()["ready"] is True
    assert d.info["token"] not in health.text
    assert d.client.get("/v1/projects").status_code == 200
    # Only one line on stdout, ever.
    assert d.proc.stdin is not None
    d.proc.stdin.close()
    assert d.wait_exit() == 0
    assert d.proc.stdout is not None and d.proc.stdout.read() == ""


def test_listens_on_loopback_only(spawn: Callable[..., Daemon]) -> None:
    d = spawn("--demo-stations")
    import socket

    lan = [a for a in socket.gethostbyname_ex(socket.gethostname())[2] if not a.startswith("127.")]
    if not lan:
        pytest.skip("no non-loopback address on this machine")
    with pytest.raises(httpx.TransportError):
        httpx.get(f"http://{lan[0]}:{d.info['port']}/v1/health", timeout=2)


def test_fixed_port_and_port_in_use(spawn: Callable[..., Daemon], tmp_path: Path) -> None:
    port = free_port()
    d = spawn("--port", str(port))
    assert d.info["port"] == port
    other = _spawn(tmp_path / "other", ("--port", str(port)), None, tmp_path / "e.log")
    assert other.wait(30) == 1
    assert not (tmp_path / "other" / "daemon.json").exists()
    assert "cannot listen" in (tmp_path / "e.log").read_text()


def test_data_dir_from_environment_and_flag_precedence(
    spawn: Callable[..., Daemon], tmp_path: Path
) -> None:
    env_dir = tmp_path / "from-env"
    d = spawn(env={"CADAI_DATA_DIR": str(env_dir)}, no_data_flag=True)
    d.data_dir = env_dir
    assert (env_dir / "daemon.json").is_file() and (env_dir / "projects").is_dir()
    flag_dir = tmp_path / "from-flag"
    d2 = spawn(env={"CADAI_DATA_DIR": str(env_dir)}, data_dir=flag_dir)
    assert (flag_dir / "daemon.json").is_file() and d2.info["pid"] != d.info["pid"]


def test_bad_flags_exit_2(tmp_path: Path) -> None:
    for flags in (
        ["--dev-origin", "https://evil.example"],
        ["--demo-fail-at", "nope"],
        ["--bogus"],
    ):
        proc = subprocess.run(
            [sys.executable, "-m", "cadai_core.daemon", "--data-dir", str(tmp_path / "d"), *flags],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        assert proc.returncode == 2 and proc.stdout == ""


def test_dev_origin_flag_widens_the_allow_list(spawn: Callable[..., Daemon]) -> None:
    d = spawn("--dev-origin", "http://localhost:5173")
    c = d.client
    assert c.get("/v1/projects", headers={"Origin": "http://localhost:5173"}).status_code == 200
    assert c.get("/v1/projects", headers={"Origin": "http://localhost:9999"}).status_code == 403
    assert c.get("/v1/projects", headers={"Origin": "app://cadai"}).status_code == 200


# ----------------------------------------------------------------------- single instance


def test_second_daemon_exits_3_with_the_existing_json(spawn: Callable[..., Daemon]) -> None:
    first = spawn("--demo-stations")
    second = spawn("--demo-stations", expect_json=True)
    assert second.wait_exit(30) == 3
    assert second.info == first.info
    assert first.proc.poll() is None
    assert json.loads(first.gate.read_text()) == first.info
    assert first.client.get("/v1/projects").status_code == 200


def test_simultaneous_starts_leave_exactly_one_daemon(
    tmp_path: Path, spawn: Callable[..., Daemon]
) -> None:
    data = tmp_path / "race"
    procs = [_spawn(data, ("--demo-stations",), None, tmp_path / f"r{i}.log") for i in range(5)]
    try:
        codes = []
        for p in procs:
            try:
                codes.append(p.wait(15))
            except subprocess.TimeoutExpired:
                codes.append(None)  # the survivor
        assert codes.count(None) == 1 and codes.count(3) == 4, codes
        survivor = next(p for p, c in zip(procs, codes, strict=True) if c is None)
        assert survivor.stdout is not None
        info = json.loads(survivor.stdout.readline())
        info.pop("decision_key")  # the handshake carries it; the gate file never does
        assert json.loads((data / "daemon.json").read_text()) == info
        for p in procs:
            if p is not survivor:
                assert p.stdout is not None and json.loads(p.stdout.readline()) == info
    finally:
        for p in procs:
            if p.poll() is None:
                p.kill()
            p.wait(10)
            for s in (p.stdin, p.stdout):
                if s:
                    s.close()


@pytest.mark.parametrize(
    "kind", ["dead pid", "live pid nobody listening", "garbage", "wrong types", "empty"]
)
def test_a_stale_gate_file_is_ignored_and_replaced(
    spawn: Callable[..., Daemon], tmp_path: Path, kind: str
) -> None:
    data = tmp_path / "stale"
    data.mkdir()
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    content = {
        "dead pid": json.dumps(
            {"port": free_port(), "token": "x" * 40, "pid": dead.pid, "version": "0"}
        ),
        "live pid nobody listening": json.dumps(
            {"port": free_port(), "token": "x" * 40, "pid": os.getpid(), "version": "0"}
        ),
        "garbage": "{not json",
        "wrong types": json.dumps({"port": "80", "token": 1, "pid": "x", "version": None}),
        "empty": "",
    }[kind]
    (data / "daemon.json").write_text(content)
    d = spawn("--demo-stations", data_dir=data)
    assert d.proc.poll() is None
    assert json.loads(d.gate.read_text()) == d.info
    assert is_owner_only(d.gate), describe_acl(d.gate)


def test_a_gate_file_pointing_at_a_foreign_http_server_is_stale(
    spawn: Callable[..., Daemon], tmp_path: Path
) -> None:
    import http.server

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"hello")

        def log_message(self, *_a: object) -> None:
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        data = tmp_path / "foreign"
        data.mkdir()
        (data / "daemon.json").write_text(
            json.dumps(
                {"port": server.server_port, "token": "x" * 40, "pid": os.getpid(), "version": "0"}
            )
        )
        d = spawn(data_dir=data)
        assert d.proc.poll() is None and d.info["port"] != server.server_port
    finally:
        server.shutdown()


# ----------------------------------------------------------------------- shutdown


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGINT])
def test_signals_shut_down_cleanly_and_remove_the_gate_file(
    spawn: Callable[..., Daemon], sig: signal.Signals
) -> None:
    d = spawn("--demo-stations")
    c = d.client
    c.get("/v1/projects")
    stop_signal(d.proc, sig)
    assert d.wait_exit() == 0
    assert not d.gate.exists()
    assert "Traceback" not in d.stderr()
    assert d.info["token"] not in d.stderr()


def test_an_open_event_stream_does_not_block_shutdown(spawn: Callable[..., Daemon]) -> None:
    d = spawn("--demo-stations")
    c = d.client
    rid = new_run(c)
    with c.stream("GET", f"/v1/runs/{rid}/events") as resp:
        assert resp.status_code == 200
        lines = resp.iter_lines()
        next(lines)
        stop_signal(d.proc, signal.SIGTERM)
        assert d.wait_exit(10) == 0
        assert list(lines) is not None  # the stream ended
    assert not d.gate.exists()


def test_parent_watch_exits_when_stdin_closes(spawn: Callable[..., Daemon]) -> None:
    d = spawn("--demo-stations", "--parent-watch")
    assert d.proc.stdin is not None
    d.proc.stdin.close()
    assert d.wait_exit() == 0
    assert not d.gate.exists()


def test_without_parent_watch_stdin_eof_is_ignored(spawn: Callable[..., Daemon]) -> None:
    d = spawn("--demo-stations")
    assert d.proc.stdin is not None
    d.proc.stdin.close()
    time.sleep(1.0)
    assert d.proc.poll() is None
    assert d.client.get("/v1/projects").status_code == 200


def test_sigkill_leaves_a_stale_gate_that_the_next_start_replaces(
    spawn: Callable[..., Daemon],
) -> None:
    d = spawn("--demo-stations")
    d.proc.kill()
    d.proc.wait(10)
    assert d.gate.exists()
    again = spawn("--demo-stations", data_dir=d.data_dir)
    assert again.info["pid"] != d.info["pid"] and again.proc.poll() is None


# ----------------------------------------------------------------------- recovery


def _interrupt_mid_station(spawn: Callable[..., Daemon], how: str) -> tuple[Path, str, str]:
    d = spawn("--demo-stations", "--demo-delay", "6")
    c = d.client
    rid = new_run(c)
    c.post(f"/v1/runs/{rid}/inputs", json={"kind": "text", "text": "x"})
    assert c.post(f"/v1/runs/{rid}/advance").status_code == 202
    deadline = time.monotonic() + 15
    while c.get(f"/v1/runs/{rid}/summary").json()["stations"][0]["status"] != "running":
        assert time.monotonic() < deadline
        time.sleep(0.02)
    time.sleep(0.2)
    if how == "kill":
        d.proc.kill()
        d.proc.wait(10)
    else:
        stop_signal(d.proc, signal.SIGTERM)
        assert d.wait_exit(15) == 0, "shutdown must not wait for the running station"
        assert not d.gate.exists()
    return d.data_dir, rid, d.info["token"]


@pytest.mark.parametrize("how", ["kill", "sigterm"])
def test_a_run_interrupted_mid_station_is_recovered_on_restart(
    spawn: Callable[..., Daemon], how: str
) -> None:
    data_dir, rid, old_token = _interrupt_mid_station(spawn, how)
    run_json = next(data_dir.glob(f"projects/*/runs/{rid}/run.json"))
    assert json.loads(run_json.read_text())["status"] == "running"  # as the crash left it

    d = spawn("--demo-stations", "--demo-delay", "0.03", data_dir=data_dir)
    assert d.info["token"] != old_token
    c = d.client
    run = c.get(f"/v1/runs/{rid}").json()
    assert run["status"] == "halted"
    intake = run["stations"][0]
    assert intake["status"] == "failed" and intake["attempts"][-1]["error"] == "interrupted"
    summary = c.get(f"/v1/runs/{rid}/summary").json()
    assert summary["blocking"]["station"] == "intake"
    assert summary["blocking"]["error"] == "interrupted"
    # The evidence stays and the run can go on.
    assert list(data_dir.glob(f"projects/*/runs/{rid}/stations/00-intake/attempt-1"))
    assert c.post(f"/v1/runs/{rid}/retry").status_code == 202
    assert run_to(c, rid, {"completed"})["status"] == "completed"
    seqs = [
        json.loads(line)["seq"]
        for line in next(data_dir.glob(f"projects/*/runs/{rid}/events.jsonl"))
        .read_text()
        .splitlines()
    ]
    assert seqs == list(range(1, len(seqs) + 1))


# ----------------------------------------------------------------------- demo stations


def test_demo_line_end_to_end_with_questions_a_failure_and_sse(
    spawn: Callable[..., Daemon],
) -> None:
    d = spawn(
        "--demo-stations",
        "--demo-delay",
        "0.03",
        "--demo-ask-at",
        "analysis",
        "--demo-fail-at",
        "numeric_verify",
    )
    c = d.client
    rid = new_run(c)
    c.post(f"/v1/runs/{rid}/inputs", json={"kind": "text", "text": "a bracket"})
    assert c.post(f"/v1/runs/{rid}/advance").status_code == 202
    run_to(c, rid, {"waiting_user"})
    asked = c.get(f"/v1/runs/{rid}/summary").json()["blocking"]["questions"]
    assert [q["id"] for q in asked] == ["demo_wall_mm"]
    deadline = time.monotonic() + 5
    while (
        c.post(f"/v1/runs/{rid}/answers", json={"answers": {"demo_wall_mm": "2"}}).status_code
        == 409
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    run_to(c, rid, {"halted"})
    blocking = c.get(f"/v1/runs/{rid}/summary").json()["blocking"]
    assert blocking["station"] == "numeric_verify"
    assert [x["id"] for x in blocking["checks"]] == ["demo.dimension"]
    deadline = time.monotonic() + 5
    while (r := c.post(f"/v1/runs/{rid}/retry")).status_code == 409:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert r.status_code == 202
    run_to(c, rid, {"completed"})
    arts = c.get(f"/v1/runs/{rid}/artifacts", params={"current": "true", "kind": "report"})
    assert len(arts.json()["artifacts"]) == 11
    with c.stream("GET", f"/v1/runs/{rid}/events", params={"after": 0}) as resp:
        got = []
        for line in resp.iter_lines():
            if line.startswith("id: "):
                got.append(int(line[4:]))
            if line.startswith("data: ") and '"completed"' in line and "run_status" in line:
                break
    assert got == list(range(1, got[-1] + 1))
    assert d.info["token"] not in d.stderr()


def test_demo_fix_station_and_waivable_checks_reach_the_summary(
    spawn: Callable[..., Daemon],
) -> None:
    d = spawn("--demo-stations", "--demo-delay", "0.03", "--demo-fail-at", "numeric_verify")
    c = d.client
    rid = new_run(c)
    assert c.post(f"/v1/runs/{rid}/advance").status_code == 202
    run_to(c, rid, {"halted"})
    (check,) = c.get(f"/v1/runs/{rid}/summary").json()["blocking"]["checks"]
    assert (check["fix_station"], check["waivable"]) == ("build", False)
    deadline = time.monotonic() + 5
    while (
        r := c.post(
            f"/v1/runs/{rid}/waive",
            json={
                "station": "numeric_verify",
                "check_ids": ["demo.dimension"],
                "reason": "try it",
            },
        )
    ).status_code == 409:  # the worker may not have released the run yet
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert r.status_code == 400


def test_demo_waive_at_lets_the_user_accept_the_warning_and_finish(
    spawn: Callable[..., Daemon],
) -> None:
    d = spawn("--demo-stations", "--demo-delay", "0.03", "--demo-waive-at", "visual_verify")
    c = d.client
    rid = new_run(c)
    assert c.post(f"/v1/runs/{rid}/advance").status_code == 202
    run_to(c, rid, {"halted"})
    (check,) = c.get(f"/v1/runs/{rid}/summary").json()["blocking"]["checks"]
    assert (check["id"], check["waivable"], check["fix_station"]) == ("demo.finish", True, None)
    deadline = time.monotonic() + 5
    while (
        r := c.post(
            f"/v1/runs/{rid}/waive",
            json={
                "station": "visual_verify",
                "check_ids": ["demo.finish"],
                "reason": "cosmetic",
            },
        )
    ).status_code == 409:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert r.status_code == 200
    while (r := c.post(f"/v1/runs/{rid}/advance")).status_code == 409:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    run_to(c, rid, {"completed"})
    stations = c.get(f"/v1/runs/{rid}/summary").json()["stations"]
    assert stations[5] == {
        "id": "visual_verify",
        "status": "passed_waived",
        "attempts": 1,
        "gate_attempts": 1,
        "failed_gates": 1,
        "waived": 1,
    }


def test_dropping_a_stream_in_the_middle_of_a_long_replay_is_quiet(
    spawn: Callable[..., Daemon],
) -> None:
    d = spawn("--demo-stations", "--demo-delay", "0.03")
    c = d.client
    rid = new_run(c)
    c.post(f"/v1/runs/{rid}/advance")
    run_to(c, rid, {"completed"})
    for _ in range(5):
        with c.stream("GET", f"/v1/runs/{rid}/events") as resp:
            lines = resp.iter_lines()
            next(lines)
            next(lines)  # leave while the server still has frames to replay
    time.sleep(0.5)
    stop_signal(d.proc, signal.SIGTERM)
    assert d.wait_exit() == 0
    assert d.stderr() == ""


def test_the_decision_key_is_in_the_stdout_handshake_and_never_in_the_gate_file(
    spawn: Callable[..., Daemon],
) -> None:
    d = spawn("--demo-stations", "--decision-key=required")
    assert d.decision_key and len(d.decision_key) >= 32
    assert d.decision_key not in d.gate.read_text()
    assert "decision_key" not in json.loads(d.gate.read_text())
    # a second starter (the MCP server, an app that attaches) is told the gate's info only
    other = spawn("--demo-stations", data_dir=d.data_dir)
    assert other.proc.wait(30) == 3 and other.decision_key is None
    assert d.decision_key not in d.stderr()
    assert d.client.get("/v1/settings").json()["decision_key"] == "required"
