"""Fixtures: an app wired to a real store and engine with scripted stations."""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from starlette.applications import Starlette
from starlette.testclient import TestClient

from cadai_core.contracts import (
    Check,
    CheckStatus,
    GateResult,
    LinePolicy,
    StationId,
    StationOutcome,
)
from cadai_core.daemon.app import create_app
from cadai_core.line.api import Station, StationContext
from cadai_core.line.engine import Engine
from cadai_core.line.fakes import Step, build_line
from cadai_core.store import ProjectStore

TOKEN = "T" * 43
AUTH = {"Authorization": f"Bearer {TOKEN}"}
PORT = 54321
BASE = f"http://127.0.0.1:{PORT}"
LEAVING_RUNNING = {"idle", "halted", "waiting_user", "waiting_agent", "completed", "cancelled"}


class MixedGateStation(Station):
    """Fails with a mix of passed, failed, not_checked and optional checks."""

    def __init__(self, station_id: StationId) -> None:
        self.id = station_id

    def run(self, ctx: StationContext) -> StationOutcome:
        if ctx.attempt > 1:
            gate = GateResult(checks=(Check(id="a", label="A", status=CheckStatus.PASSED),),
                              summary="now fine")
            return StationOutcome(gate=gate)
        checks = (
            Check(id="a.pass", label="A", status=CheckStatus.PASSED),
            Check(id="hole.2.position", label="Hole", status=CheckStatus.FAILED,
                  expected="x=10", actual="x=12", message="off by 2 mm", fix_hint="move left",
                  fix_station=StationId.BUILD),
            Check(id="cosmetic", label="C", status=CheckStatus.FAILED, required=False,
                  message="meh"),
            Check(id="vol", label="Volume", status=CheckStatus.NOT_CHECKED,
                  message="no mesh yet"),
        )
        return StationOutcome(gate=GateResult(checks=checks, summary="2 checks block"))


@dataclass
class Rig:
    store: ProjectStore
    engine: Engine
    app: Starlette
    client: TestClient
    stations: Mapping[StationId, Station]
    data_dir: Path

    def anon(self, **headers: str) -> TestClient:
        """A client without the token (no lifespan: do not use it for streaming)."""
        return TestClient(self.app, base_url=BASE, headers=headers,
                          raise_server_exceptions=False)

    def new_run(self) -> str:
        pid = self.client.post("/v1/projects", json={"name": "demo"}).json()["id"]
        return self.client.post(f"/v1/projects/{pid}/runs").json()["id"]

    def wait(self, run_id: str, until: Callable[[str], bool] | None = None,
             timeout: float = 10.0) -> dict[str, Any]:
        until = until or (lambda s: s in LEAVING_RUNNING)
        deadline = time.monotonic() + timeout
        while True:
            run = self.client.get(f"/v1/runs/{run_id}").json()
            if until(run["status"]):
                return run
            assert time.monotonic() < deadline, f"run stuck at {run['status']}"
            time.sleep(0.01)

    def wait_idle_worker(self, run_id: str, timeout: float = 5.0) -> None:
        """The HTTP status flips before the worker thread has released its slot."""
        d = self.app.state.daemon
        deadline = time.monotonic() + timeout
        while d.worker.is_busy(run_id):
            assert time.monotonic() < deadline, "worker slot never released"
            time.sleep(0.005)


def build_rig(
    tmp_path: Path,
    scripts: Mapping[StationId, Sequence[Step]] | None = None,
    *,
    delay: float = 0.0,
    extra: Mapping[StationId, Station] | None = None,
    policy: LinePolicy | None = None,
    **app_kwargs: Any,
) -> Rig:
    data_dir = tmp_path / "data"
    store = ProjectStore(data_dir)
    stations: dict[StationId, Station] = dict(build_line(scripts, delay=delay))
    stations.update(extra or {})
    engine = Engine(store, stations, policy)
    app = create_app(store, engine, TOKEN, PORT, **app_kwargs)
    client = TestClient(app, base_url=BASE, headers=dict(AUTH), raise_server_exceptions=False)
    client.__enter__()
    return Rig(store, engine, app, client, stations, data_dir)


@pytest.fixture
def make_rig(tmp_path: Path) -> Iterator[Callable[..., Rig]]:
    rigs: list[Rig] = []

    def factory(*args: Any, **kwargs: Any) -> Rig:
        rig = build_rig(tmp_path / f"rig{len(rigs)}", *args, **kwargs)
        rigs.append(rig)
        return rig

    yield factory
    for rig in rigs:
        rig.client.__exit__(None, None, None)


@pytest.fixture
def rig(make_rig: Callable[..., Rig]) -> Rig:
    return make_rig()


# --------------------------------------------------------------------------- live server


@dataclass
class Live:
    rig: Rig
    url: str
    client: httpx.Client


@pytest.fixture
def live(tmp_path: Path) -> Iterator[Callable[..., Live]]:
    """Real uvicorn on a loopback port (ASGI test transports buffer streams)."""
    cleanups: list[Callable[[], None]] = []

    def start(
        scripts: Mapping[StationId, Sequence[Step]] | None = None,
        *,
        delay: float = 0.0,
        extra: Mapping[StationId, Station] | None = None,
        data_dir: Path | None = None,
        **app_kwargs: Any,
    ) -> Live:
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        sock.listen(64)
        port = sock.getsockname()[1]
        data_dir = data_dir or tmp_path / f"live{len(cleanups)}" / "data"
        store = ProjectStore(data_dir)
        stations: dict[StationId, Station] = dict(build_line(scripts, delay=delay))
        stations.update(extra or {})
        engine = Engine(store, stations)
        app = create_app(store, engine, TOKEN, port, **app_kwargs)
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", timeout_graceful_shutdown=1))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        deadline = time.monotonic() + 5
        while not server.started:
            assert time.monotonic() < deadline, "server did not start"
            time.sleep(0.01)
        client = httpx.Client(base_url=f"http://127.0.0.1:{port}", headers=dict(AUTH), timeout=10)
        rig = Rig(store, engine, app, None, stations, data_dir)  # type: ignore[arg-type]

        def stop() -> None:
            client.close()
            server.should_exit = True
            thread.join(10)
            sock.close()

        cleanups.append(stop)
        return Live(rig, f"http://127.0.0.1:{port}", client)

    yield start
    for stop in reversed(cleanups):
        stop()


def free_port() -> int:
    with closing(socket.socket()) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
