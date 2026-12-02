"""Finding, starting and talking to the cadai daemon (stdlib only, blocking; callers use threads).

The MCP server holds no state about runs. It only remembers the gate info (port, token) of the
daemon it talks to and re-reads it when that daemon is gone. The token never leaves this module
except in the ``Authorization`` header: ``redact`` scrubs it from any text that is returned.
"""

from __future__ import annotations

import http.client
import json
import logging
import subprocess
import sys
import threading
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from cadai_core.daemon import gate
from cadai_core.mcp.errors import DaemonError, ToolError

log = logging.getLogger("cadai_core.mcp")

LOG_NAME = "mcp-daemon.log"
_REQUEST_TIMEOUT = 30.0
#: Tells the daemon which kind of client this is (the UI shows "Claude session open").
CLIENT_HEADER = {"X-Cadai-Client": "mcp"}
#: A daemon this server starts exits by itself when nobody has used it for this long (seconds).
DEFAULT_IDLE_EXIT = 600


def header_text(raw: str | None) -> str | None:
    """A client name or version as an HTTP header value: printable ASCII only, at most 64
    characters (the daemon cleans it again; it never trusts this)."""
    if raw is None:
        return None
    text = "".join(ch for ch in raw if " " <= ch <= "~").strip()[:64].strip()
    return text or None


def _detached() -> dict[str, Any]:
    """``Popen`` arguments that start the daemon in a session/process group of its own."""
    if sys.platform == "win32":  # pragma: no cover - exercised by a unit test through a stub
        flags = getattr(subprocess, "DETACHED_PROCESS", 0x00000008) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200
        )
        return {"creationflags": flags}
    return {"start_new_session": True}


def _raise_for(status: int, raw: bytes) -> None:
    try:
        err = json.loads(raw)["error"]
        raise DaemonError(status, str(err["code"]), str(err["message"]), err.get("hint"))
    except (ValueError, KeyError, TypeError):
        raise DaemonError(status, "unknown", f"unexpected daemon answer: {raw[:200]!r}") from None


class DaemonLink:
    def __init__(
        self,
        data_dir: Path,
        *,
        spawn: bool = True,
        daemon_args: Sequence[str] = (),
        startup_timeout: float = 30.0,
    ) -> None:
        self.client_name: str | None = None
        self.client_version: str | None = None
        self.data_dir = Path(data_dir)
        self.spawn = spawn
        self.daemon_args = tuple(daemon_args)
        self.startup_timeout = startup_timeout
        self.generation = 0  # bumped each time a different daemon is adopted
        self._info: dict[str, Any] | None = None
        #: Every token this link has ever held. ``reset`` forgets the gate info but a token
        #: that is already in an error text or log line must still be masked afterwards.
        self._tokens: set[str] = set()
        self._lock = threading.Lock()
        self._children: list[subprocess.Popen[bytes]] = []

    # ------------------------------------------------------------------ discovery

    def _remember(self, info: dict[str, Any]) -> None:
        token = info.get("token")
        if isinstance(token, str) and token:
            self._tokens.add(token)

    def redact(self, text: str) -> str:
        """Mask every token this link knows (the current one and any earlier one)."""
        known = set(self._tokens)
        current = (self._info or {}).get("token")
        if isinstance(current, str) and current:
            known.add(current)
        for token in sorted(known, key=len, reverse=True):
            text = text.replace(token, "[token]")
        return text

    def reset(self) -> None:
        with self._lock:
            self._info = None

    def ensure(self) -> dict[str, Any]:
        """Gate info of a healthy daemon: the cached one while its process lives, else find/start."""
        with self._lock:
            for child in self._children:
                child.poll()  # reap a daemon we started and that has since died
            self._children = [c for c in self._children if c.returncode is None]
            if self._info is not None and gate._pid_alive(self._info["pid"]):
                return self._info
            info = gate.discover(self.data_dir)
            if info is None:
                info = self._start()
            self._remember(info)
            self._info = info
            self.generation += 1
            return info

    def _start(self) -> dict[str, Any]:
        if not self.spawn:
            raise ToolError(
                f"No cadai daemon is running for data dir {self.data_dir} and this MCP server was "
                "started with --no-spawn. Start the cadai app, or run: "
                f"python -m cadai_core.daemon --data-dir {self.data_dir}"
            )
        self.data_dir.mkdir(parents=True, exist_ok=True)
        log_path = self.data_dir / LOG_NAME
        cmd = [
            sys.executable,
            "-m",
            "cadai_core.daemon",
            "--data-dir",
            str(self.data_dir),
            "--idle-exit",
            str(DEFAULT_IDLE_EXIT),
            *self.daemon_args,
        ]
        # A detached process of its own: the UI may use this daemon too, so it outlives us.
        with log_path.open("ab") as errlog:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=errlog,
                start_new_session=True,
                close_fds=True,
            )
        self._children.append(proc)
        deadline = time.monotonic() + self.startup_timeout
        while True:
            info = gate.discover(self.data_dir, timeout=0.5)
            if info is not None:
                return info
            code = proc.poll()
            if code is not None and code != 3:  # 3 = another daemon owns the dir: keep probing
                raise ToolError(
                    self._start_failure(f"the daemon exited with code {code}", log_path)
                )
            if time.monotonic() >= deadline:
                raise ToolError(
                    self._start_failure(
                        f"the daemon did not answer within {self.startup_timeout:.0f}s", log_path
                    )
                )
            time.sleep(0.1)

    def _start_failure(self, why: str, log_path: Path) -> str:
        try:
            tail = "\n".join(log_path.read_text(errors="replace").splitlines()[-5:])
        except OSError:
            tail = ""
        text = f"Could not start the cadai daemon: {why}. Log: {log_path}"
        return self.redact(text + (f"\n{tail}" if tail else ""))

    # ------------------------------------------------------------------ who is connected

    def set_client(self, name: str | None, version: str | None) -> None:
        """The connected AI client's own name and version (``clientInfo`` of ``initialize``);
        sent with every later request so the app can say who is connected."""
        self.client_name, self.client_version = header_text(name), header_text(version)

    def _client_headers(self) -> dict[str, str]:
        out = dict(CLIENT_HEADER)
        if self.client_name:
            out["X-Cadai-Client-Name"] = self.client_name
            if self.client_version:
                out["X-Cadai-Client-Version"] = self.client_version
        return out

    # ------------------------------------------------------------------ requests

    def _connection(self, info: dict[str, Any], timeout: float) -> http.client.HTTPConnection:
        return http.client.HTTPConnection("127.0.0.1", info["port"], timeout=timeout)

    def request(self, method: str, path: str, body: Any | None = None) -> Any:
        raw = self._send(method, path, body)
        return json.loads(raw) if raw else None

    def request_bytes(self, path: str) -> bytes:
        """GET a file (artifact content): the raw bytes."""
        return self._send("GET", path, None, accept="*/*")

    def _send(
        self, method: str, path: str, body: Any | None, accept: str = "application/json"
    ) -> bytes:
        """One request. A refused connection (daemon gone) or a 401 (a new daemon with a new
        token) rediscovers or restarts the daemon and tries once more; both mean the request
        was not processed, so repeating it is safe."""
        for attempt in (0, 1):
            info = self.ensure()
            conn = self._connection(info, _REQUEST_TIMEOUT)
            headers = {
                "Authorization": f"Bearer {info['token']}",
                "Accept": accept,
                **self._client_headers(),
            }
            payload = None
            if body is not None:
                payload = json.dumps(body).encode()
                headers["Content-Type"] = "application/json"
            try:
                conn.request(method, path, payload, headers)
                resp = conn.getresponse()
                raw = resp.read()
            except OSError as exc:
                retry = isinstance(exc, ConnectionRefusedError) or method == "GET"
                self.reset()
                if retry and attempt == 0:
                    continue
                raise ToolError(
                    self.redact(
                        f"Lost the connection to the cadai daemon ({type(exc).__name__}). "
                        "The request may or may not have been applied: check with line status or "
                        "project get before repeating it."
                    )
                ) from None
            finally:
                conn.close()
            if resp.status == 401 and attempt == 0:
                self.reset()
                continue
            if resp.status >= 400:
                _raise_for(resp.status, raw)
            return raw
        raise AssertionError("unreachable")  # pragma: no cover

    # ------------------------------------------------------------------ presence

    def heartbeat(self) -> bool:
        """Tell a running daemon that this MCP session is alive. Never starts a daemon."""
        with self._lock:
            info = self._info
        if info is None or not gate._pid_alive(info["pid"]):
            info = gate.discover(self.data_dir, timeout=0.5)
        if info is None:
            return False
        self._remember(info)
        conn = self._connection(info, 3.0)
        try:
            conn.request(
                "GET",
                "/v1/clients",
                headers={"Authorization": f"Bearer {info['token']}", **self._client_headers()},
            )
            return conn.getresponse().status == 200
        except OSError:
            return False
        finally:
            conn.close()

    def start_heartbeat(self, interval: float) -> None:
        """Send ``heartbeat`` every ``interval`` seconds on a daemon thread, for the session."""

        def loop() -> None:
            while True:
                try:
                    self.heartbeat()
                except Exception:  # presence is best effort
                    log.debug("heartbeat failed", exc_info=True)
                time.sleep(interval)

        threading.Thread(target=loop, name="cadai-mcp-heartbeat", daemon=True).start()

    # ------------------------------------------------------------------ waiting (SSE)

    def wait_for_run(self, rid: str, timeout_s: float) -> tuple[dict[str, Any], bool]:
        """Block until the run leaves ``running`` or ``timeout_s`` passes: ``(summary, timed_out)``.

        Subscribes to the SSE stream (after the run's last known event, so nothing is missed),
        then checks the summary; every ``run_status`` event triggers another check.
        """
        deadline = time.monotonic() + timeout_s
        summary_path = f"/v1/runs/{rid}/summary"
        while True:
            run = self.request("GET", f"/v1/runs/{rid}")
            if run["status"] != "running":
                return self.request("GET", summary_path), False
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return self.request("GET", summary_path), True
            try:
                done = self._follow(rid, run["last_event_seq"], remaining, summary_path)
            except OSError:  # the daemon died or closed the stream: look again (restarts it)
                self.reset()
                continue
            if done is not None:
                return done, False
            # stream ended without a verdict (daemon shutting down) or time is up: loop re-checks
            if time.monotonic() >= deadline:
                return self.request("GET", summary_path), True
            time.sleep(0.2)

    def _follow(
        self, rid: str, after: int, remaining: float, summary_path: str
    ) -> dict[str, Any] | None:
        info = self.ensure()
        conn = self._connection(info, max(remaining, 0.1))
        deadline = time.monotonic() + remaining
        try:
            conn.request(
                "GET",
                f"/v1/runs/{rid}/events?after={after}",
                headers={
                    "Authorization": f"Bearer {info['token']}",
                    "Accept": "text/event-stream",
                    **self._client_headers(),
                },
            )
            resp = conn.getresponse()
            if resp.status >= 400:
                _raise_for(resp.status, resp.read())
            event = ""
            opened = False
            while True:
                if conn.sock is not None:
                    conn.sock.settimeout(max(deadline - time.monotonic(), 0.05))
                try:
                    line = resp.readline()
                except TimeoutError:
                    return None
                if not line:
                    return None
                text = line.decode("utf-8", "replace").strip()
                if text == ": open":
                    opened = True  # subscribed: nothing after this point can be missed
                    summary = self.request("GET", summary_path)
                    if summary["status"] != "running":
                        return summary
                elif text.startswith("event:"):
                    event = text[6:].strip()
                elif text == "" and event:
                    if event == "run_status" and opened:
                        summary = self.request("GET", summary_path)
                        if summary["status"] != "running":
                            return summary
                    event = ""
                if time.monotonic() >= deadline:
                    return None
        finally:
            conn.close()
