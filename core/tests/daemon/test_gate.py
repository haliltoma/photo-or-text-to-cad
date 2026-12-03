"""Gate file helpers and the single-daemon lock."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from cadai_core.daemon import gate
from cadai_core.daemon._perms import describe_acl, is_owner_only

INFO = {"port": 1234, "token": "t" * 43, "pid": 4242, "version": "1"}


def test_write_gate_is_owner_only_atomic_and_replaces(tmp_path: Path) -> None:
    gate.write_gate(tmp_path, INFO)
    gate.write_gate(tmp_path, {**INFO, "port": 99})
    path = gate.gate_path(tmp_path)
    assert is_owner_only(path), describe_acl(path)
    assert json.loads(path.read_text())["port"] == 99
    assert [p.name for p in tmp_path.iterdir()] == ["daemon.json"]  # no temp leftovers


def test_failed_write_leaves_the_old_file_and_no_temp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate.write_gate(tmp_path, INFO)

    def explode(*_a: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", explode)
    with pytest.raises(OSError, match="disk full"):
        gate.write_gate(tmp_path, {**INFO, "port": 5})
    monkeypatch.undo()
    assert gate.read_gate(tmp_path) == INFO
    assert [p.name for p in tmp_path.iterdir()] == ["daemon.json"]


def test_read_gate_rejects_malformed_files(tmp_path: Path) -> None:
    assert gate.read_gate(tmp_path) is None
    for text in ["", "[]", "{", json.dumps({**INFO, "port": "1"}),
                 json.dumps({"port": 1})]:
        gate.gate_path(tmp_path).write_text(text)
        assert gate.read_gate(tmp_path) is None


def test_remove_gate_only_removes_our_own(tmp_path: Path) -> None:
    gate.write_gate(tmp_path, INFO)
    gate.remove_gate(tmp_path, pid=1)  # someone else's
    assert gate.gate_path(tmp_path).exists()
    gate.remove_gate(tmp_path, pid=INFO["pid"])
    assert not gate.gate_path(tmp_path).exists()
    gate.remove_gate(tmp_path, pid=INFO["pid"])  # already gone: no error


def test_discover_ignores_a_dead_or_silent_daemon(tmp_path: Path) -> None:
    assert gate.discover(tmp_path) is None
    gate.write_gate(tmp_path, {**INFO, "pid": os.getpid(), "port": 1})  # nothing on port 1
    assert gate.discover(tmp_path, timeout=0.2) is None


def test_lock_is_exclusive_and_released(tmp_path: Path) -> None:
    first, second = gate.DaemonLock(tmp_path), gate.DaemonLock(tmp_path)
    assert first.acquire() is True
    assert second.acquire() is False
    first.release()
    assert second.acquire() is True
    second.release()


def test_default_data_dir_is_per_user_and_named_after_the_app() -> None:
    d = gate.default_data_dir()
    assert d.name == "cadai-maker" and d.is_absolute() and Path.home() in d.parents
