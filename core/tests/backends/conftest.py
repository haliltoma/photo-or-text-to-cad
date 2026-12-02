"""Shared fixtures for backend tests."""

from __future__ import annotations

import time
from pathlib import Path

import psutil
import pytest

from cadai_core.backends.build123d_backend import Build123dBackend
from cadai_core.backends.sandbox import SandboxMode, WeakSandbox, default_sandbox


@pytest.fixture(scope="session")
def backend() -> Build123dBackend:
    return Build123dBackend()


@pytest.fixture(scope="session")
def sandbox():
    return default_sandbox()


@pytest.fixture(scope="session")
def weak():
    """A sandbox with no kernel isolation: used as a positive control for escape tests."""
    return WeakSandbox("test control")


requires_kernel_sandbox = pytest.mark.skipif(
    default_sandbox().mode is SandboxMode.WEAK,
    reason="no kernel sandbox on this platform (weak mode only)",
)


def wait_gone(pid: int, timeout: float = 5.0) -> bool:
    """True once no process of that id (and no member of its process group) is left."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        alive = psutil.pid_exists(pid)
        try:
            import os

            os.killpg(pid, 0)
            group = True
        except (ProcessLookupError, PermissionError):
            group = False
        if not alive and not group:
            return True
        time.sleep(0.05)
    return False


@pytest.fixture
def out(tmp_path: Path) -> Path:
    d = tmp_path / "out"
    d.mkdir()
    return d
