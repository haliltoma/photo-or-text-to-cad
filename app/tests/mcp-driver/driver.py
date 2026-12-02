"""Drives the real cadai MCP server (stdio) with the official Python SDK client.

Run with the core venv: ``core/.venv/bin/python driver.py --data-dir DIR [--mcp-arg ARG]...``

Protocol (JSON lines):
  stdout, once connected:  {"ready": true}
  stdin:   {"id": 1, "op": "call", "tool": "line", "args": {...}}   one request per line
           {"id": 2, "op": "tools"}                                  list the tool names
           {"id": 3, "op": "close"}                                  end the session and exit
  stdout:  {"id": 1, "ok": true, "is_error": false, "text": "...", "data": {...}}
           {"id": 1, "ok": false, "error": "..."}                    the driver itself failed
Requests run concurrently (a blocking `wait` does not hold up the next request). Closing stdin
ends the session too. Logs go to stderr; stdout carries protocol lines only.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import anyio
from mcp import Client
from mcp.client.stdio import StdioServerParameters

CALL_TIMEOUT_S = 330.0  # above the MCP `wait` maximum (300 s)


def emit(lock: anyio.Lock, message: dict[str, Any]) -> Any:
    async def write() -> None:
        async with lock:
            sys.stdout.write(json.dumps(message) + "\n")
            sys.stdout.flush()

    return write()


async def handle(client: Client, lock: anyio.Lock, request: dict[str, Any],
                 done: anyio.Event) -> None:
    rid = request.get("id")
    try:
        op = request.get("op")
        if op == "call":
            with anyio.fail_after(CALL_TIMEOUT_S):
                result = await client.call_tool(request["tool"], request.get("args") or {})
            text = "\n".join(c.text for c in result.content if c.type == "text")
            await emit(lock, {"id": rid, "ok": True, "is_error": bool(result.is_error),
                              "text": text, "data": result.structured_content})
        elif op == "tools":
            listed = await client.list_tools()
            await emit(lock, {"id": rid, "ok": True, "tools": [t.name for t in listed.tools]})
        elif op == "close":
            await emit(lock, {"id": rid, "ok": True})
            done.set()
        else:
            await emit(lock, {"id": rid, "ok": False, "error": f"unknown op {op!r}"})
    except Exception as exc:  # noqa: BLE001 - reported to the test, never fatal for the session
        await emit(lock, {"id": rid, "ok": False, "error": f"{type(exc).__name__}: {exc}"})


async def read_lines(send: Any, done: anyio.Event) -> None:
    while not done.is_set():
        line = await anyio.to_thread.run_sync(sys.stdin.readline, abandon_on_cancel=True)
        if not line:  # stdin closed: the test is gone
            done.set()
            return
        if line.strip():
            await send(json.loads(line))


async def main(data_dir: Path, mcp_args: list[str]) -> None:
    base = {k: v for k, v in os.environ.items() if not k.startswith("CADAI_")}
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "cadai_core.mcp", "--data-dir", str(data_dir), *mcp_args],
        env={**base, "PYTHONUNBUFFERED": "1"},
    )
    lock = anyio.Lock()
    done = anyio.Event()
    async with Client(params, cache=None) as client, anyio.create_task_group() as tg:
        await emit(lock, {"ready": True})

        async def dispatch(request: dict[str, Any]) -> None:
            tg.start_soon(handle, client, lock, request, done)

        tg.start_soon(read_lines, dispatch, done)
        await done.wait()
        await anyio.sleep(0.05)  # let the reply to "close" flush
        tg.cancel_scope.cancel()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--mcp-arg", action="append", default=[])
    ns = parser.parse_args()
    try:
        anyio.run(main, ns.data_dir, ns.mcp_arg)
    finally:
        sys.stdout.flush()
        os._exit(0)  # a blocked stdin reader thread must not keep us alive
