"""The fake AI's scripted MCP behaviour: runs the tool calls of a script through the REAL MCP server.

Usage: python mcp_act.py <config.json> <script.json> <run_id>
``script.json`` is ``{"actions": [{"tool": "line", "args": {...}}]}``; ``{run}`` in any string is replaced by the
run id, and a string value ``@file:<path>`` is replaced by that file's text. One line per call is printed.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

import anyio
from mcp import Client
from mcp.client.stdio import StdioServerParameters
from mcp.types import Implementation


def fill(value: Any, run: str) -> Any:
    if isinstance(value, str):
        if value.startswith("@file:"):
            return Path(value[len("@file:") :]).read_text(encoding="utf-8")
        return value.replace("{run}", run)
    if isinstance(value, list):
        return [fill(v, run) for v in value]
    if isinstance(value, dict):
        return {k: fill(v, run) for k, v in value.items()}
    return value


async def main(config_path: Path, script_path: Path, run: str) -> None:
    config = json.loads(config_path.read_text(encoding="utf-8"))
    server = config["mcpServers"]["cadai"]
    params = StdioServerParameters(
        command=server["command"],
        args=list(server.get("args", [])),
        env={**os.environ, "PYTHONUNBUFFERED": "1"},
    )
    script = json.loads(script_path.read_text(encoding="utf-8"))
    async with Client(params, client_info=Implementation(name="Fake AI", version="0.0.1"), cache=None) as client:
        for action in script["actions"]:
            args = fill(action["args"], run)
            result = await client.call_tool(action["tool"], args)
            text = "\n".join(c.text for c in result.content if c.type == "text")
            print(f"MCP: {action['tool']} {args.get('action')} error={bool(result.is_error)} {text[:160]!r}", flush=True)


if __name__ == "__main__":
    try:
        anyio.run(main, Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
    finally:
        sys.stdout.flush()
        os._exit(0)
