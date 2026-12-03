"""Windows Job Object limits for the sandbox's "limited" mode (ctypes, no extra dependency).

A Job Object is NOT a security sandbox: it gives a process tree that dies with its job, a hard
memory ceiling, a hard process-count ceiling, a CPU-time ceiling and UI restrictions (no
access to other programs' windows, clipboard, display settings). It does not restrict files
or network. The sandbox polls limits itself (so it can say *why* it killed); the job is the
kernel-enforced backstop and makes ``TerminateJobObject`` kill the whole tree at once.
"""

from __future__ import annotations

import ctypes
import subprocess
import sys
from ctypes import wintypes

# Importable everywhere (the import-graph test loads every module); only usable on Windows.
_k32 = ctypes.WinDLL("kernel32", use_last_error=True) if sys.platform == "win32" else None

JOB_OBJECT_LIMIT_JOB_TIME = 0x4
JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x8
JOB_OBJECT_LIMIT_JOB_MEMORY = 0x200
JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION = 0x400
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
_EXTENDED_LIMIT_INFORMATION = 9
_BASIC_UI_RESTRICTIONS = 4
_UI_ALL = 0xFF  # handles, clipboard r/w, system parameters, display settings, atoms, desktop, exit


class _BasicLimits(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class _IoCounters(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint64) for n in ("r", "w", "o", "rb", "wb", "ob")]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _BasicLimits),
        ("IoInfo", _IoCounters),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class _UiRestrictions(ctypes.Structure):
    _fields_ = [("UIRestrictionsClass", wintypes.DWORD)]


if _k32 is not None:
    _k32.CreateJobObjectW.restype = wintypes.HANDLE
    _k32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
    _k32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        wintypes.LPVOID,
        wintypes.DWORD,
    ]
    _k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]


def _check(ok: int, what: str) -> None:
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error(), what)


def create_job(memory_mb: int, max_children: int, timeout_s: float) -> object:
    """A job whose limits are a backstop for what the supervisor polls (memory x2, process
    count x4 + 8, CPU time 4x the wall-clock timeout)."""
    job = _k32.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error(), "CreateJobObject")
    info = _ExtendedLimits()
    b = info.BasicLimitInformation
    b.LimitFlags = (
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        | JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION
        | JOB_OBJECT_LIMIT_ACTIVE_PROCESS
        | JOB_OBJECT_LIMIT_JOB_MEMORY
        | JOB_OBJECT_LIMIT_JOB_TIME
    )
    b.ActiveProcessLimit = (max_children + 2) * 4 + 8
    b.PerJobUserTimeLimit = int((timeout_s * 4 + 30) * 10_000_000)  # 100 ns units
    info.JobMemoryLimit = int(memory_mb * 2 * 2**20)
    _check(
        _k32.SetInformationJobObject(
            job, _EXTENDED_LIMIT_INFORMATION, ctypes.byref(info), ctypes.sizeof(info)
        ),
        "SetInformationJobObject(limits)",
    )
    ui = _UiRestrictions(_UI_ALL)
    _check(
        _k32.SetInformationJobObject(
            job, _BASIC_UI_RESTRICTIONS, ctypes.byref(ui), ctypes.sizeof(ui)
        ),
        "SetInformationJobObject(ui)",
    )
    return job


def assign(job: object, proc: subprocess.Popen) -> None:
    _check(_k32.AssignProcessToJobObject(job, int(proc._handle)), "AssignProcessToJobObject")


def terminate(job: object) -> None:
    _k32.TerminateJobObject(job, 1)


def close(job: object) -> None:
    _k32.CloseHandle(job)
