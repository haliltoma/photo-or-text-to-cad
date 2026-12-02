import json
import subprocess
import sys
from dataclasses import dataclass

import httpx
import pytest

ALLOWED_ORIGIN = "app://cadai"


@dataclass
class Daemon:
    base: str
    token: str
    proc: subprocess.Popen

    @property
    def auth(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"}

    def client(self) -> httpx.Client:
        return httpx.Client(base_url=self.base, headers=self.auth, timeout=30)


@pytest.fixture(scope="session")
def daemon():
    proc = subprocess.Popen(
        [sys.executable, "-m", "cadai_daemon", "--allow-origin", ALLOWED_ORIGIN, "--watch-stdin"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    info = json.loads(proc.stdout.readline())
    yield Daemon(f"http://127.0.0.1:{info['port']}", info["token"], proc)
    proc.stdin.close()  # parent-death signal: the daemon must exit by itself
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        pytest.fail("daemon did not exit after stdin closed")


@pytest.fixture
def client(daemon):
    with daemon.client() as c:
        yield c


def read_sse(client: httpx.Client, run_id: str, until) -> list[dict]:
    """Collect SSE events until `until(events)` is true."""
    events: list[dict] = []
    with client.stream("GET", f"/runs/{run_id}/events") as resp:
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")
        for line in resp.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
                if until(events):
                    break
    return events
