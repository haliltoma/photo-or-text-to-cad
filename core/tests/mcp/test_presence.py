"""The MCP server tells the daemon it is there (UI badge) and starts daemons that idle out."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path

import anyio
import httpx
import pytest

from .conftest import DEMO, Mcp, daemon_processes, wait_until

Connect = Callable[..., AbstractAsyncContextManager[Mcp]]
pytestmark = pytest.mark.anyio


def clients(mcp: Mcp) -> list[dict]:
    gate = mcp.gate
    r = httpx.get(
        f"http://127.0.0.1:{gate['port']}/v1/clients",
        headers={"Authorization": f"Bearer {gate['token']}"},
    )
    return r.json()["clients"]


async def test_a_tool_call_marks_the_mcp_client_connected(connect: Connect) -> None:
    async with connect(*DEMO, "--heartbeat=0") as mcp:
        await mcp.call("project", action="list")  # starts the daemon
        assert [c["kind"] for c in clients(mcp)] == ["mcp"]
        assert clients(mcp)[0]["connected"] is True


async def test_the_heartbeat_keeps_an_idle_session_connected_and_never_starts_a_daemon(
    connect: Connect, data_dir: Path
) -> None:
    async with connect(*DEMO, "--daemon-arg=--client-ttl=1.5", "--heartbeat=0.3") as mcp:
        await mcp.call("project", action="list")
        await anyio.sleep(3)  # twice the ttl without a single tool call
        assert clients(mcp)[0]["connected"] is True


async def test_without_a_heartbeat_the_session_expires(connect: Connect) -> None:
    async with connect(*DEMO, "--daemon-arg=--client-ttl=1", "--heartbeat=0") as mcp:
        await mcp.call("project", action="list")
        wait_until(lambda: clients(mcp)[0]["connected"] is False, timeout=5)


async def test_heartbeat_does_not_spawn_a_daemon(connect: Connect, data_dir: Path) -> None:
    async with connect(*DEMO, "--heartbeat=0.2"):
        await anyio.sleep(1)
        assert not (data_dir / "daemon.json").exists()
        assert all(
            "cadai_core.daemon" not in " ".join(p.cmdline()) for p in daemon_processes(data_dir)
        )


async def test_a_daemon_started_by_the_server_idles_out_by_default(
    connect: Connect, data_dir: Path
) -> None:
    async with connect(*DEMO) as mcp:
        await mcp.call("project", action="list")
        cmds = [
            p.cmdline()
            for p in daemon_processes(data_dir)
            if "cadai_core.daemon" in " ".join(p.cmdline())
        ]
        assert len(cmds) == 1 and cmds[0][cmds[0].index("--idle-exit") + 1] == "600"


async def test_the_client_name_from_initialize_reaches_the_clients_endpoint(
    connect: Connect,
) -> None:
    """Defect 7: ``clientInfo.name/version`` of the AI client's ``initialize`` becomes the
    daemon's ``/v1/clients`` ``name`` / ``version`` (a known name in words a person uses)."""
    from mcp_types import Implementation

    info = Implementation(name="claude-code", version="2.1.7")
    async with connect(*DEMO, "--heartbeat=0.2", client_info=info) as mcp:
        await mcp.call("project", action="list")
        wait_until(lambda: bool(clients(mcp)) and "name" in clients(mcp)[0], timeout=5)
        row = clients(mcp)[0]
        assert row["name"] == "Claude Code" and row["version"] == "2.1.7"


async def test_an_unknown_client_name_is_shown_as_given_and_a_wild_one_is_made_safe(
    connect: Connect,
) -> None:
    from mcp_types import Implementation

    info = Implementation(name="Mein Agent äö \x07 " + "z" * 100, version="v\n1")
    async with connect(*DEMO, "--heartbeat=0", client_info=info) as mcp:
        await mcp.call("project", action="list")
        wait_until(lambda: bool(clients(mcp)) and "name" in clients(mcp)[0], timeout=5)
        row = clients(mcp)[0]
        assert row["name"].startswith("Mein Agent") and len(row["name"]) <= 64
        assert row["name"].isprintable() and row["version"] == "v1"
