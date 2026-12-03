"""Fixtures: the MCP server as a real subprocess, driven by the official SDK client."""

from __future__ import annotations

import contextlib
import json
import os
import signal
import sys
import time
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import anyio
import psutil
import pytest
from mcp import Client
from mcp.client.stdio import StdioServerParameters
from mcp_types import Implementation

CALL_TIMEOUT = 60.0


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@dataclass
class Reply:
    text: str
    data: Any
    is_error: bool
    #: image content blocks (base64 data, mime type), in order
    images: list[tuple[str, str]] = field(default_factory=list)


class Mcp:
    """A connected MCP client with a call helper."""

    def __init__(self, client: Client, data_dir: Path) -> None:
        self.client = client
        self.data_dir = data_dir

    async def call(self, tool: str, **arguments: Any) -> Reply:
        with anyio.fail_after(CALL_TIMEOUT):
            result = await self.client.call_tool(tool, arguments)
        text = "\n".join(c.text for c in result.content if c.type == "text")
        images = [(c.data, c.mime_type) for c in result.content if c.type == "image"]
        return Reply(text, result.structured_content, result.is_error, images)

    @property
    def gate(self) -> dict[str, Any]:
        return json.loads((self.data_dir / "daemon.json").read_text())


def _env() -> dict[str, str]:
    base = {k: v for k, v in os.environ.items() if not k.startswith("CADAI_")}
    return {**base, "PYTHONUNBUFFERED": "1"}


def _params(data_dir: Path, *flags: str) -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "cadai_core.mcp", "--data-dir", str(data_dir), *flags],
        env=_env(),
    )


def daemon_processes(data_dir: Path) -> list[psutil.Process]:
    """Every process started with this data dir (daemons and MCP servers)."""
    found = []
    for proc in psutil.process_iter(["cmdline"]):
        cmd = proc.info["cmdline"] or []
        if str(data_dir) in cmd and any("cadai_core" in part for part in cmd):
            found.append(proc)
    # on Windows a venv's python.exe starts the interpreter as a child: count the daemon once
    if sys.platform != "win32":
        return found
    by_pid = {p.pid: p for p in found}

    def relaunch(p: psutil.Process) -> bool:
        try:
            parent = by_pid.get(p.ppid())
        except psutil.Error:  # it just exited
            return False
        if parent is None:
            return False
        args = parent.info["cmdline"][1:]
        return bool(args) and (p.info["cmdline"] or [])[-len(args) :] == args

    return [p for p in found if not relaunch(p)]


def _kill_all(data_dir: Path) -> None:
    for sig in (signal.SIGTERM, getattr(signal, "SIGKILL", signal.SIGTERM)):
        procs = daemon_processes(data_dir)
        for p in procs:
            with contextlib.suppress(psutil.Error):
                p.send_signal(sig)
        psutil.wait_procs(procs, timeout=5)


@pytest.fixture
def data_dir(tmp_path: Path) -> Iterator[Path]:
    path = tmp_path / "data"
    path.mkdir()
    if os.environ.get("CADAI_CI_ALLOW_LIMITED") == "1":
        # the daemon is a child process: it reads the user's saved choice from its data dir
        (path / "settings.json").write_text('{"sandbox_policy": "allow_limited"}', encoding="utf-8")
    yield path
    _kill_all(path)
    assert daemon_processes(path) == []


@pytest.fixture
def connect(data_dir: Path) -> Callable[..., AbstractAsyncContextManager[Mcp]]:
    """``async with connect("--daemon-arg=--demo-stations") as mcp``."""

    @asynccontextmanager
    async def _connect(
        *flags: str, client_info: Implementation | None = None, decisions: str = "relay"
    ) -> AsyncIterator[Mcp]:
        # Most tests play user and AI in one: the AI relays the user's answers, which the daemon
        # allows only in "relay" mode. ``decisions="app_only"`` is the default of the real daemon.
        flags = (*flags, f"--daemon-arg=--human-decisions={decisions}")
        # cache=None: every tools/list really goes to the server
        async with Client(_params(data_dir, *flags), cache=None, client_info=client_info) as client:
            yield Mcp(client, data_dir)

    return _connect


DEMO = ("--daemon-arg=--demo-stations", "--daemon-arg=--demo-delay=0.05")


def wait_until(predicate: Callable[[], bool], timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, "condition not reached"
        time.sleep(0.05)


# --------------------------------------------------------------------------- the print stations

from tests.slicer.conftest import real_manager, test_home  # noqa: F401  (shared slicer home)
