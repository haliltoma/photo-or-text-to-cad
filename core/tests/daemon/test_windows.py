"""Finding G: the code paths Windows takes, imitated on any platform.

On Windows ``os.kill(pid, 0)`` terminates the process, ``os.fchmod`` does not exist and the
asyncio loops refuse ``add_signal_handler``; the daemon and the MCP link must not rely on any
of them.
"""

from __future__ import annotations

import asyncio
import json
import os
import signal
import subprocess
import sys
import textwrap
import threading
from pathlib import Path

import pytest

from cadai_core.daemon import __main__ as daemon_main
from cadai_core.daemon import gate
from cadai_core.mcp import daemon_link

from .test_process import pids_of


@pytest.fixture
def windows(monkeypatch: pytest.MonkeyPatch) -> list[tuple[int, int]]:
    """Pretend to be Windows: ``os.kill`` is a trap that records its calls, ``fchmod`` is gone."""
    calls: list[tuple[int, int]] = []

    def kill(pid: int, sig: int) -> None:
        calls.append((pid, sig))
        raise AssertionError("os.kill must not be used to probe a process (it kills on Windows)")

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(os, "kill", kill)
    monkeypatch.delattr(os, "fchmod", raising=False)
    return calls


def test_pid_alive_never_signals_the_process(
    windows: list[tuple[int, int]], monkeypatch: pytest.MonkeyPatch
) -> None:
    # psutil's Windows backend asks the OS without signalling; stand in for it here
    monkeypatch.setattr(gate.psutil, "pid_exists", lambda pid: pid == 4242)
    assert gate._pid_alive(4242) is True
    assert gate._pid_alive(4243) is False
    assert gate._pid_alive(0) is False and gate._pid_alive(-5) is False
    assert windows == []  # os.kill was never called


def test_pid_alive_survives_a_psutil_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(pid: int) -> bool:
        raise gate.psutil.Error("denied")

    monkeypatch.setattr(gate.psutil, "pid_exists", boom)
    assert gate._pid_alive(1234) is False


def test_pid_alive_on_a_real_child_and_after_it_exits() -> None:
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        assert gate._pid_alive(proc.pid)
    finally:
        proc.kill()
        proc.wait()
    assert not gate._pid_alive(proc.pid)


def test_the_gate_file_is_written_without_fchmod(
    windows: list[tuple[int, int]], tmp_path: Path
) -> None:
    info = {"port": 1, "token": "t" * 43, "pid": os.getpid(), "version": "x"}
    gate.write_gate(tmp_path, info)
    assert gate.read_gate(tmp_path) == info


def test_the_mcp_link_detaches_the_daemon_without_posix_sessions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if sys.platform != "win32":
        assert daemon_link._detached() == {"start_new_session": True}
    monkeypatch.setattr(sys, "platform", "win32")
    flags = daemon_link._detached()["creationflags"]
    assert flags & 0x00000008 and flags & 0x00000200  # DETACHED_PROCESS | NEW_PROCESS_GROUP


class WindowsLoop:
    """An event loop that, like the Windows ones, cannot do ``add_signal_handler``."""

    def __init__(self) -> None:
        self.scheduled: list[object] = []

    def add_signal_handler(self, sig: int, callback: object) -> None:
        raise NotImplementedError

    def call_soon_threadsafe(self, callback: object) -> None:
        self.scheduled.append(callback)


def test_without_loop_signal_support_the_classic_handlers_stop_the_daemon(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    installed: dict[int, object] = {}

    def record(sig: int, handler: object) -> object:
        installed[sig] = handler
        return signal.SIG_DFL

    monkeypatch.setattr(signal, "signal", record)
    loop, stopped = WindowsLoop(), []
    restore = daemon_main.install_shutdown_signals(loop, lambda: stopped.append(1))  # type: ignore[arg-type]
    assert {signal.SIGINT, signal.SIGTERM} <= set(installed)
    installed[signal.SIGINT](signal.SIGINT, None)  # type: ignore[operator]
    assert len(loop.scheduled) == 1
    loop.scheduled[0]()  # type: ignore[operator]
    assert stopped == [1]
    restore()


def test_sigbreak_is_handled_where_it_exists(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(signal, "SIGBREAK", 21, raising=False)
    seen: list[int] = []
    monkeypatch.setattr(signal, "signal", lambda sig, handler: seen.append(sig) or signal.SIG_DFL)
    daemon_main.install_shutdown_signals(WindowsLoop(), lambda: None)  # type: ignore[arg-type]
    assert 21 in seen


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="the Windows event loop has no add_signal_handler and os.kill(SIGTERM) kills the test run",
)
def test_a_loop_with_signal_support_uses_it_and_removes_the_handlers() -> None:
    async def scenario() -> None:
        loop = asyncio.get_running_loop()
        hit = asyncio.Event()
        restore = daemon_main.install_shutdown_signals(loop, hit.set)
        os.kill(os.getpid(), signal.SIGTERM)
        await asyncio.wait_for(hit.wait(), 5)
        restore()

    if threading.current_thread() is not threading.main_thread():
        pytest.skip("signals need the main thread")
    asyncio.run(scenario())


@pytest.mark.skipif(
    sys.platform == "win32", reason="forces the Windows situation on a Unix loop; see the next test"
)
def test_the_daemon_shuts_down_cleanly_when_the_loop_cannot_handle_signals(
    tmp_path: Path,
) -> None:
    """End to end in a subprocess: the Windows situation is forced by making the loop refuse."""
    script = textwrap.dedent("""
        import asyncio, sys
        from asyncio import unix_events
        def refuse(self, *args, **kwargs):
            raise NotImplementedError
        unix_events._UnixSelectorEventLoop.add_signal_handler = refuse
        from cadai_core.daemon.__main__ import main
        sys.exit(main(["--data-dir", sys.argv[1]]))
    """)
    proc = subprocess.Popen([sys.executable, "-c", script, str(tmp_path / "data")],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        line = proc.stdout.readline()
        assert json.loads(line)["pid"] in pids_of(proc)
        proc.send_signal(signal.SIGINT)
        assert proc.wait(timeout=15) == 0, proc.stderr.read()
    finally:
        if proc.poll() is None:
            proc.kill()
    assert not (tmp_path / "data" / "daemon.json").exists()  # cleaned up like a normal exit


@pytest.mark.skipif(sys.platform != "win32", reason="Ctrl+Break is the Windows stop request")
def test_ctrl_break_stops_the_real_daemon_cleanly_on_windows(tmp_path: Path) -> None:
    proc = subprocess.Popen(
        [sys.executable, "-m", "cadai_core.daemon", "--data-dir", str(tmp_path / "data")],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
    )
    try:
        line = proc.stdout.readline()
        assert json.loads(line)["pid"] in pids_of(proc)
        proc.send_signal(signal.CTRL_BREAK_EVENT)
        assert proc.wait(timeout=20) == 0, proc.stderr.read()
    finally:
        if proc.poll() is None:
            proc.kill()
    assert not (tmp_path / "data" / "daemon.json").exists()
