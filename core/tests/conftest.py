"""Shared fixtures: temp store, deterministic clock."""

from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from cadai_core.store import ProjectStore


class FakeClock:
    """Each call returns a time one second later than the previous call (thread-safe)."""

    def __init__(self) -> None:
        self._now = datetime(2026, 12, 1, tzinfo=UTC)
        self._lock = threading.Lock()

    def __call__(self) -> datetime:
        with self._lock:
            self._now += timedelta(seconds=1)
            return self._now


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def store(tmp_path: Path, clock: FakeClock) -> ProjectStore:
    return ProjectStore(tmp_path / "data", clock=clock)
