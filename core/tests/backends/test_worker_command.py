"""One place decides how a worker process is started (packaged apps have no Python)."""

from __future__ import annotations

import json
import sys

import pytest

from cadai_core.backends.build123d_backend import Build123dBackend
from cadai_core.backends.worker_cmd import (
    WORKER_COMMAND_ENV,
    WORKER_SCRIPT,
    parse_worker_command,
    worker_command,
)

from .conftest import requires_kernel_sandbox

ABS = sys.executable  # any absolute path


def test_default_is_this_interpreter_running_the_worker_script(monkeypatch):
    monkeypatch.delenv(WORKER_COMMAND_ENV, raising=False)
    assert worker_command() == [sys.executable, "-I", str(WORKER_SCRIPT)]


def test_environment_variable_replaces_the_command(monkeypatch):
    cmd = [ABS, "--worker"]
    monkeypatch.setenv(WORKER_COMMAND_ENV, json.dumps(cmd))
    assert worker_command() == cmd


def test_argument_wins_over_the_environment(monkeypatch):
    monkeypatch.setenv(WORKER_COMMAND_ENV, json.dumps([ABS, "--env"]))
    assert worker_command([ABS, "--arg"]) == [ABS, "--arg"]


@pytest.mark.parametrize(
    "raw",
    ["not json", "[]", '"a string"', "[1, 2]", '["relative/app", "--worker"]', '["", "x"]'],
)
def test_bad_commands_are_refused(raw):
    with pytest.raises(ValueError, match=WORKER_COMMAND_ENV):
        parse_worker_command(raw)


@requires_kernel_sandbox
def test_a_build_runs_through_an_explicit_worker_command(tmp_path):
    """Same command as the default, but named: proves the configured path is the one used."""
    backend = Build123dBackend(worker_command=[sys.executable, "-I", str(WORKER_SCRIPT)])
    r = backend.build("from build123d import *\nresult = Box(2, 3, 4)\n", tmp_path / "o")
    assert r.ok, r.error
    assert r.measurements.volume_mm3 == pytest.approx(24.0)


def test_a_broken_command_fails_the_build_cleanly_not_the_process(tmp_path):
    from cadai_core.backends.sandbox import WeakSandbox

    backend = Build123dBackend(
        sandbox=WeakSandbox("t"),
        allow_weak_sandbox=True,
        worker_command=[sys.executable, "-I", "-c", "raise SystemExit(3)"],
    )
    r = backend.build("from build123d import *\nresult = Box(1, 1, 1)\n", tmp_path / "o")
    assert not r.ok and "code 3" in r.error
