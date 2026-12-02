"""Errors of the MCP layer. Both end up as ``isError: true`` tool results."""

from __future__ import annotations


class ToolError(Exception):
    """A problem the model can fix or act on; the message says how."""


class DaemonError(ToolError):
    """The daemon answered with an error body (API.md, "Errors")."""

    def __init__(self, status: int, code: str, message: str, hint: str | None = None) -> None:
        text = f"{message} (daemon: {status} {code})"
        if hint:
            text += f" Hint: {hint}"
        super().__init__(text)
        self.status, self.code, self.message, self.hint = status, code, message, hint
