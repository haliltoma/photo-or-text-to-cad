"""Shared fixtures: temp store, deterministic clock."""

from __future__ import annotations

import os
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


# --------------------------------------------------------------------------- CI layers
#
# Every test belongs to exactly one layer (selected with ``-m``):
#   fast      contracts, engine, store, daemon, MCP, station logic (no real OCP/OrcaSlicer)
#   geometry  build123d/OCP + sandbox + verification + printability
#   slicer    needs a real OrcaSlicer download (weekly / manual in CI)
# ``fast`` is "everything else", so a new test can never fall out of CI.

_GEOMETRY_DIRS = ("backends", "verify", "printability")
_GEOMETRY_FILES = {
    "stations/test_build.py",
    "stations/test_deliver.py",
    "stations/test_f2_visual.py",
    "stations/test_f3_visual.py",
    "stations/test_print_real_analyzer.py",
    "stations/test_real_line.py",
    "stations/test_visual.py",
    "stations/test_visual_cavity.py",
    "stations/test_visual_f4.py",
    "stations/test_visual_views.py",
    "stations/test_print_feedback.py",
    "stations/test_print_stations.py",
    "mcp/test_real_flow.py",
    "mcp/test_real_parts.py",
    "mcp/test_real_parts_f4.py",
    "mcp/test_render.py",
    "mcp/test_print_flow.py",
    "daemon/test_real_line.py",
    "daemon/test_preview.py",
    "mcp/test_guides.py",
    "mcp/test_input_view.py",
    "stations/test_registry.py",
    "stations/test_numeric_station.py",
}
_SLICER_FIXTURES = {"real_manager"}  # everything that installs / runs a real OrcaSlicer


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "fast: CI layer: no real OCP / OrcaSlicer")
    config.addinivalue_line("markers", "geometry: CI layer: build123d + sandbox + verification")
    config.addinivalue_line("markers", "slicer: CI layer: downloads and runs a real OrcaSlicer")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    root = Path(__file__).parent
    for item in items:
        rel = Path(str(item.path)).relative_to(root).as_posix()
        top = rel.split("/")[0]
        if (top == "slicer" and item.get_closest_marker("slow")) or (
            _SLICER_FIXTURES & set(item.fixturenames)
        ):
            item.add_marker(pytest.mark.slicer)
        elif top in _GEOMETRY_DIRS or rel in _GEOMETRY_FILES:
            item.add_marker(pytest.mark.geometry)
        else:
            item.add_marker(pytest.mark.fast)


no_fifo = pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no named pipes on this platform")


@pytest.fixture(scope="session", autouse=True)
def _ci_limited_sandbox_where_no_strong_one_exists():
    """Windows has no strong sandbox. CI sets ``CADAI_CI_ALLOW_LIMITED=1`` there so the
    geometry layer can still exercise the real build123d line in limited mode (the Job Object
    sandbox). This is a test harness switch only: the product's switch is the user's setting."""
    from cadai_core.backends import sandbox as sbmod

    if os.environ.get("CADAI_CI_ALLOW_LIMITED") == "1":
        sbmod.set_sandbox_policy("allow_limited")
    yield
    sbmod.set_sandbox_policy("strong_only")
