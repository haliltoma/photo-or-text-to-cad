"""The fake AI's MCP side: connects to the server named in the --mcp-config file as a real MCP client.

Usage: python mcp_client.py <config.json>
Reads ``mcpServers.cadai`` (command + args), starts that server over stdio, lists the projects through the
`project` tool and then stays connected until it is killed (the server keeps the daemon's client heartbeat).
Prints one line per step to stdout so the terminal shows what happened.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import anyio
from mcp import Client
from mcp.client.stdio import StdioServerParameters
from mcp.types import Implementation


async def main(config_path: Path) -> None:
    config = json.loads(config_path.read_text(encoding="utf-8"))
    server = config["mcpServers"]["cadai"]
    params = StdioServerParameters(
        command=server["command"],
        args=list(server.get("args", [])),
        env={**os.environ, "PYTHONUNBUFFERED": "1"},
    )
    async with Client(params, client_info=Implementation(name="Fake AI", version="0.0.1"), cache=None) as client:
        print("MCP: connected", flush=True)
        result = await client.call_tool("project", {"action": "list"})
        text = "\n".join(c.text for c in result.content if c.type == "text")
        print(f"MCP: project list ok={not result.is_error} {json.dumps(text)[:300]}", flush=True)
        await anyio.sleep_forever()


if __name__ == "__main__":
    try:
        anyio.run(main, Path(sys.argv[1]))
    finally:
        sys.stdout.flush()
        os._exit(0)
