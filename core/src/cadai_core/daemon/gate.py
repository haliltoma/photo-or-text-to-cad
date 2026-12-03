"""Discovery: the gate file ``<data_dir>/daemon.json`` and the single-daemon lock.

The gate file tells other clients (the MCP shim, a second daemon) where the running daemon
listens and which token it uses, so it is written ``0600`` and atomically. A gate file only
counts if its pid is alive *and* ``GET /v1/health`` answers on its port; anything else is
stale and gets replaced. A lock file (``flock``, released by the OS when the process dies)
closes the race of two daemons starting in the same instant.
"""

from __future__ import annotations

import contextlib
import errno
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import psutil

from cadai_core.daemon._perms import make_owner_only

try:
    import fcntl
except ImportError:  # Windows: msvcrt byte-range locking does the same job
    fcntl = None  # type: ignore[assignment]
    import msvcrt

GATE_NAME = "daemon.json"
LOCK_NAME = "daemon.lock"
APP_NAME = "cadai-maker"
#: Never go through an environment proxy to reach loopback.
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def default_data_dir() -> Path:
    """Platform user-data directory for cadai-maker."""
    home = Path.home()
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / APP_NAME
    if sys.platform == "win32":  # pragma: no cover
        return Path(os.environ.get("APPDATA", home / "AppData" / "Roaming")) / APP_NAME
    return Path(os.environ.get("XDG_DATA_HOME", home / ".local" / "share")) / APP_NAME


def gate_path(data_dir: Path) -> Path:
    return Path(data_dir) / GATE_NAME


def write_gate(data_dir: Path, info: dict[str, Any]) -> None:
    """Atomic, owner-only write (mkstemp creates the file 0600; chmod makes it explicit)."""
    path = gate_path(data_dir)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".daemon.", suffix=".tmp")
    try:
        if hasattr(os, "fchmod"):
            os.fchmod(fd, 0o600)
        else:  # Windows: an ACL for the current user alone
            make_owner_only(tmp)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(info, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def read_gate(data_dir: Path) -> dict[str, Any] | None:
    try:
        raw = json.loads(gate_path(data_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    ok = (
        isinstance(raw, dict)
        and isinstance(raw.get("port"), int)
        and isinstance(raw.get("token"), str)
        and isinstance(raw.get("pid"), int)
        and isinstance(raw.get("version"), str)
    )
    return raw if ok else None


def remove_gate(data_dir: Path, pid: int | None = None) -> None:
    """Delete the gate file, but only ours: never a successor's."""
    if pid is not None:
        info = read_gate(data_dir)
        if info is not None and info["pid"] != pid:
            return
    with contextlib.suppress(OSError):
        gate_path(data_dir).unlink()


def _pid_alive(pid: int) -> bool:
    """Is there a process with this pid? Never signals it: on Windows ``os.kill(pid, 0)``
    terminates the process, so the platform-neutral psutil check is used everywhere."""
    if pid <= 0:
        return False
    try:
        return psutil.pid_exists(pid)
    except (OSError, psutil.Error):
        return False


def _healthy(port: int, timeout: float) -> bool:
    url = f"http://127.0.0.1:{port}/v1/health"
    try:
        with _OPENER.open(url, timeout=timeout) as resp:
            return resp.status == 200 and json.load(resp).get("status") == "ok"
    except (OSError, ValueError, urllib.error.URLError):
        return False


def discover(data_dir: Path, timeout: float = 1.0) -> dict[str, Any] | None:
    """The running daemon's gate info, or ``None`` when the file is missing or stale."""
    info = read_gate(data_dir)
    if info is None or not _pid_alive(info["pid"]) or not _healthy(info["port"], timeout):
        return None
    return info


def wait_for_daemon(data_dir: Path, timeout: float) -> dict[str, Any] | None:
    """Poll ``discover`` (a daemon that holds the lock may still be starting)."""
    deadline = time.monotonic() + timeout
    while True:
        info = discover(data_dir, timeout=0.5)
        if info is not None or time.monotonic() >= deadline:
            return info
        time.sleep(0.1)


class DaemonLock:
    """Exclusive, process-lifetime lock on ``<data_dir>/daemon.lock``."""

    def __init__(self, data_dir: Path) -> None:
        self._path = Path(data_dir) / LOCK_NAME
        self._fd: int | None = None

    def acquire(self) -> bool:
        """False when another daemon holds it (``flock`` on POSIX, ``msvcrt.locking`` on Windows;
        both are released by the OS when the process dies)."""
        fd = os.open(self._path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            if fcntl is not None:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            else:
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except BlockingIOError:
            os.close(fd)
            return False
        except OSError as exc:
            os.close(fd)
            # Windows: EACCES/EDEADLK = locked elsewhere; anything else (a filesystem without
            # lock support) falls back to the health probe
            return not (fcntl is None and exc.errno in (errno.EACCES, errno.EDEADLK))
        self._fd = fd
        return True

    def release(self) -> None:
        if self._fd is not None:
            with contextlib.suppress(OSError):
                os.close(self._fd)
            self._fd = None
