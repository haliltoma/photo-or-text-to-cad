"""``python -m cadai_core.mcp``: the MCP server on stdio (add it to Claude Code or Desktop)."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from collections.abc import Sequence
from pathlib import Path

import anyio
from mcp.server.stdio import stdio_server

from cadai_core.daemon import gate
from cadai_core.mcp.daemon_link import DaemonLink
from cadai_core.mcp.server import build_server


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cadai-mcp", description="cadai-maker MCP server (stdio)")
    p.add_argument(
        "--data-dir",
        type=Path,
        default=os.environ.get("CADAI_DATA_DIR"),
        help="data directory of the daemon (default: CADAI_DATA_DIR or the user-data dir)",
    )
    p.add_argument(
        "--no-spawn", action="store_true", help="never start a daemon; fail when none is running"
    )
    p.add_argument(
        "--daemon-arg",
        action="append",
        default=[],
        metavar="ARG",
        help="extra flag for a daemon this server starts, e.g. --daemon-arg=--demo-stations",
    )
    p.add_argument(
        "--startup-timeout",
        type=float,
        default=30.0,
        metavar="SECONDS",
        help="how long to wait for a daemon this server starts",
    )
    p.add_argument(
        "--heartbeat",
        type=float,
        default=5.0,
        metavar="SECONDS",
        help="how often to tell a running daemon this session is alive (0 = never)",
    )
    return p


async def _serve(link: DaemonLink) -> None:
    server = build_server(link)
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.WARNING,
        stream=sys.stderr,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    data_dir = (args.data_dir or gate.default_data_dir()).expanduser().resolve()
    link = DaemonLink(
        data_dir,
        spawn=not args.no_spawn,
        daemon_args=args.daemon_arg,
        startup_timeout=args.startup_timeout,
    )
    if args.heartbeat > 0:
        link.start_heartbeat(args.heartbeat)
    anyio.run(_serve, link)
    return 0


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)  # blocking daemon threads must not delay the exit
