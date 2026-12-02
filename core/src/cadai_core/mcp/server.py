"""The MCP server: stdio transport, two tools, a thin client of the daemon."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import threading
from collections.abc import Callable
from typing import Any

import mcp_types as types
from mcp.server.lowlevel import Server

from cadai_core.daemon._version import __version__
from cadai_core.mcp import tools
from cadai_core.mcp.daemon_link import DaemonLink
from cadai_core.mcp.errors import ToolError

log = logging.getLogger("cadai_core.mcp")


async def _in_thread[T](fn: Callable[..., T], *args: Any) -> T:
    """Run a blocking call on a daemon thread: a waiting call never keeps the process alive."""
    loop = asyncio.get_running_loop()
    fut: asyncio.Future[T] = loop.create_future()

    def deliver(setter: Callable[[Any], None], value: Any) -> None:
        if not fut.done():
            setter(value)

    def target() -> None:
        try:
            result = fn(*args)
        except BaseException as exc:  # noqa: BLE001 - handed to the awaiting coroutine
            outcome: tuple[Callable[[Any], None], Any] = (fut.set_exception, exc)
        else:
            outcome = (fut.set_result, result)
        try:
            loop.call_soon_threadsafe(deliver, *outcome)
        except RuntimeError:  # loop closed: the server is gone
            pass

    threading.Thread(target=target, daemon=True, name="cadai-mcp-io").start()
    return await fut


class LinkBackend(tools.Backend):
    def __init__(self, link: DaemonLink) -> None:
        self.link = link

    async def request(self, method: str, path: str, body: Any | None = None) -> Any:
        return await _in_thread(self.link.request, method, path, body)

    async def request_bytes(self, path: str) -> bytes:
        return await _in_thread(self.link.request_bytes, path)

    async def wait_for_run(self, rid: str, timeout_s: float) -> tuple[dict[str, Any], bool, bool]:
        before = self.link.generation
        summary, timed_out = await _in_thread(self.link.wait_for_run, rid, timeout_s)
        # generation moves on the very first connection too; only a change mid-wait counts
        return summary, timed_out, self.link.generation != before and before > 0


def _error(text: str) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(type="text", text=text)], is_error=True)


def build_server(link: DaemonLink) -> Server:
    backend = LinkBackend(link)

    def note_client(ctx: Any) -> None:
        """Pass the client's own name on to the daemon (best effort: it only decorates the app's
        "who is connected" line)."""
        try:
            info = ctx.session.client_params.client_info
            link.set_client(info.name, getattr(info, "version", None))
        except AttributeError:
            pass

    async def list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        note_client(ctx)
        return types.ListToolsResult(tools=list(tools.TOOLS))

    async def call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        note_client(ctx)
        try:
            result = await tools.call(backend, params.name, params.arguments)
            text, structured = result
        except ToolError as exc:
            return _error(link.redact(str(exc)))
        except Exception as exc:  # noqa: BLE001 - never let a bug kill the session
            log.error("tool %s failed: %s", params.name, type(exc).__name__)
            return _error(
                f"Internal error in the cadai MCP server ({type(exc).__name__}). "
                "Retry once; if it repeats, tell the user."
            )
        text = link.redact(text)
        structured = json.loads(link.redact(json.dumps(structured)))
        content: list[Any] = [types.TextContent(type="text", text=text)]
        content += [
            types.ImageContent(
                type="image",
                data=base64.b64encode(image.png).decode("ascii"),
                mime_type=image.mime,
            )
            for image in getattr(result, "images", ())
        ]
        return types.CallToolResult(content=content, structured_content=structured)

    return Server(
        "cadai",
        version=__version__,
        instructions=tools.SERVER_INSTRUCTIONS,
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )
