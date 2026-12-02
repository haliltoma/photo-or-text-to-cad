"""Small shared helpers: atomic JSON writes, a cross-process lock, process-tree cleanup."""

from __future__ import annotations

import contextlib
import json
import os
import re
import signal
import sys
import tempfile
import unicodedata
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psutil


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def atomic_write_text(path: Path, text: str) -> None:
    """Write via a temp file in the same directory, then rename: readers never see half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def atomic_write_json(path: Path, data: Any) -> None:
    atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True))


def read_json(path: Path) -> Any:
    """JSON with an optional UTF-8 BOM (some stock profiles carry one)."""
    return json.loads(path.read_text(encoding="utf-8-sig"))


class LockBusy(RuntimeError):
    """Another process or thread holds the lock."""


@contextlib.contextmanager
def file_lock(path: Path, *, wait_s: float = 0.0) -> Iterator[None]:
    """Exclusive advisory lock on ``path``; the OS drops it if the holder dies.

    ``wait_s=0`` fails at once with ``LockBusy`` (an install must not queue silently behind
    another one); a positive value polls that long.
    """
    import time

    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    deadline = time.monotonic() + wait_s
    try:
        while True:
            try:
                _lock_fd(fd)
                break
            except OSError as e:
                if time.monotonic() >= deadline:
                    raise LockBusy(f"locked: {path.name}") from e
                time.sleep(0.05)
        try:
            yield
        finally:
            _unlock_fd(fd)
    finally:
        os.close(fd)


if sys.platform == "win32":  # pragma: no cover - not exercised on the dev machine
    import msvcrt

    def _lock_fd(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)

    def _unlock_fd(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _lock_fd(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock_fd(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


def kill_tree(pid: int) -> None:
    """Kill a process and every descendant (the slicer may spawn helpers)."""
    try:
        parent = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return
    procs = [*parent.children(recursive=True), parent]
    for p in procs:
        with contextlib.suppress(psutil.Error):
            p.send_signal(signal.SIGKILL if sys.platform != "win32" else signal.SIGTERM)
    psutil.wait_procs(procs, timeout=5)


_TURKISH = str.maketrans({"ı": "i", "İ": "i", "ß": "ss"})


def fold(text: str) -> str:
    """Case- and accent-insensitive form (Turkish dotted/dotless i included)."""
    t = text.translate(_TURKISH).casefold()
    t = unicodedata.normalize("NFKD", t)
    return "".join(c for c in t if not unicodedata.combining(c))


_NUM = re.compile(r"^-?(0|[1-9]\d*)(\.\d+)?$")


def normalize_scalar(v: Any) -> Any:
    """OrcaSlicer stores almost everything as strings; turn plain numbers into numbers."""
    if isinstance(v, str) and _NUM.match(v):
        return float(v) if "." in v else int(v)
    return v


def normalize_value(v: Any) -> Any:
    if isinstance(v, list):
        return [normalize_scalar(x) for x in v]
    return normalize_scalar(v)
