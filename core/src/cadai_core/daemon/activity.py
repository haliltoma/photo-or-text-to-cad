"""Who is talking to the daemon, and since when (clients badge, idle shutdown).

``Activity`` is fed by the security middleware for every request that passed the Host/Origin
gate. A request that carries ``X-Cadai-Client: mcp`` *and* a valid token marks the MCP client
as seen; it counts as "connected" for ``client_ttl`` seconds after its last request (the MCP
server sends a heartbeat while its session lives). ``IdleGuard`` decides when a daemon that
nobody uses any more should exit by itself (``--idle-exit``).
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

CLIENT_HEADER = "x-cadai-client"
CLIENT_NAME_HEADER = "x-cadai-client-name"
CLIENT_VERSION_HEADER = "x-cadai-client-version"
KNOWN_CLIENTS = ("mcp",)
DEFAULT_CLIENT_TTL = 20.0
MAX_CLIENT_TEXT = 64

#: What MCP clients call themselves in ``initialize`` (``clientInfo.name``), as a person says it.
#: Matched on the lower-cased name; an unknown name is shown as it is.
HUMAN_CLIENT_NAMES = {
    "claude-code": "Claude Code",
    "claude-ai": "Claude",
    "claude-desktop": "Claude Desktop",
    "codex": "Codex",
    "codex-mcp-client": "Codex",
    "codex_cli_rs": "Codex",
    "cursor-vscode": "Cursor",
    "gemini-cli": "Gemini CLI",
    "gemini-cli-mcp-client": "Gemini CLI",
    "windsurf-client": "Windsurf",
    "cline": "Cline",
    "zed": "Zed",
    "visual studio code": "VS Code",
    "vscode": "VS Code",
}


def clean_client_text(raw: str | None) -> str | None:
    """A client-supplied name or version made safe to log and to show: printable characters
    only (no controls, no line breaks), at most ``MAX_CLIENT_TEXT`` of them; None if nothing
    is left. The text is still data: the log writes it escaped (``%r``) and JSON escapes it."""
    if raw is None:
        return None
    text = "".join(ch for ch in raw if ch.isprintable()).strip()[:MAX_CLIENT_TEXT].strip()
    return text or None


def human_client_name(name: str) -> str:
    return HUMAN_CLIENT_NAMES.get(name.casefold(), name)


class Activity:
    def __init__(
        self,
        client_ttl: float = DEFAULT_CLIENT_TTL,
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.client_ttl = client_ttl
        self._clock = clock
        self._wall = wall
        self._lock = threading.Lock()
        self.last_request = clock()
        self._seen: dict[str, float] = {}
        self._info: dict[str, tuple[str | None, str | None]] = {}

    def record(self, client: str | None, authenticated: bool) -> None:
        """Called once per request that passed the Host/Origin gate."""
        now = self._clock()
        with self._lock:
            self.last_request = now
            if authenticated and client in KNOWN_CLIENTS:
                self._seen[client] = now

    def note_client(
        self, client: str | None, authenticated: bool, name: str | None, version: str | None
    ) -> None:
        """The client's own words (``clientInfo`` of its MCP ``initialize``); with a valid token
        only. A request without a name keeps the last one."""
        shown = clean_client_text(name)
        if not authenticated or client not in KNOWN_CLIENTS or shown is None:
            return
        with self._lock:
            self._info[client] = (human_client_name(shown), clean_client_text(version))

    def clients(self) -> list[dict[str, Any]]:
        """Every client kind seen so far; ``connected`` = seen within ``client_ttl``."""
        now = self._clock()
        with self._lock:
            seen = dict(self._seen)
            info = dict(self._info)
        out = []
        for kind, at in sorted(seen.items()):
            row: dict[str, Any] = {
                "kind": kind,
                "connected": now - at <= self.client_ttl,
                "last_seen_at": (self._wall() - timedelta(seconds=now - at)).isoformat(),
            }
            name, version = info.get(kind, (None, None))
            if name is not None:
                row["name"] = name
                if version is not None:
                    row["version"] = version
            out.append(row)
        return out


class IdleGuard:
    """``tick()`` says whether the daemon has been unused for ``idle_exit`` seconds.

    Unused = no line job running, no SSE stream open and no request for that long. While the
    parent (the UI that owns the daemon, ``--parent-watch``) is alive the daemon never counts
    as idle; the clock starts when the parent is gone (or at start when there is none).
    """

    def __init__(
        self,
        idle_exit: float,
        activity: Activity,
        in_use: Callable[[], bool],
        *,
        has_parent: bool,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.idle_exit = idle_exit
        self._activity = activity
        self._in_use = in_use
        self._clock = clock
        self._has_parent = has_parent
        self._since = clock()

    def parent_gone(self) -> None:
        self._since = self._clock()
        self._has_parent = False

    def tick(self) -> bool:
        now = self._clock()
        if self._has_parent:
            return False
        if self._in_use():
            self._since = now
            return False
        last = max(self._since, self._activity.last_request)
        return now - last >= self.idle_exit
