"""Run untrusted code in a separate, killable child process with real isolation.

Threat model (docs/research/04, section 7): not a determined attacker but buggy or
prompt-injected AI code that must not leak data, reach the network, hurt the disk or hang
the daemon. Python-level import filters are NOT relied on; isolation is enforced by the
kernel where the platform offers it.

Modes (always reported in ``SandboxResult.mode``; never downgraded silently):

* ``SandboxMode.SEATBELT`` (macOS): ``sandbox-exec`` profile, default deny. No network, no
  process creation (fork/exec), signals only to itself, writes only into ``write_dirs``.
  File reads are an allow-list (Python runtime, system libraries, ``read_dirs``,
  ``write_dirs``); see ``_SYSTEM_READ`` for what stays open and why. Environment is rebuilt
  from scratch.
* ``SandboxMode.BWRAP`` (Linux with bubblewrap and unprivileged user namespaces): new
  user/pid/ipc/uts/net/cgroup namespaces (no network), a minimal read-only view of the system
  (``/usr``, the Python runtime, ``read_dirs``), writes only into ``write_dirs``, home and
  project invisible, and a seccomp filter installed by an in-sandbox shim (no fork/exec, no
  ``kill``, no new namespaces, no ptrace). Probed once with a real run; if it fails the mode
  does not exist (:func:`sandbox_status` says why and what to install).
* ``SandboxMode.WEAK`` ("limited" for users; Windows, Linux without bubblewrap, macOS without
  ``sandbox-exec``): only child-process limits (own process group / Windows Job Object,
  wall-clock timeout, RSS polling, rlimits, output cap, clean environment). It does NOT stop
  network, file or process access. ``default_sandbox`` logs a warning and
  ``require_strong=True`` raises :class:`SandboxUnavailable` instead. Whether it may be used
  at all is the user's choice (:func:`get_sandbox_policy`).

Every mode also gives: wall-clock timeout, disk quota (size and entry count of scratch +
write dirs), memory ceiling (RSS of the whole process tree is
polled; kernels on macOS do not enforce RLIMIT_AS), process-count ceiling, bounded
stdout/stderr (tail kept), and the whole process group killed on any breach.
"""

from __future__ import annotations

import contextlib
import dataclasses
import logging
import os
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from abc import ABC, abstractmethod
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Literal

import psutil

from cadai_core.backends.worker_cmd import WORKER_COMMAND_ENV, worker_command

log = logging.getLogger(__name__)

SANDBOX_EXEC = "/usr/bin/sandbox-exec"


IS_WINDOWS = sys.platform == "win32"


class SandboxMode(StrEnum):
    SEATBELT = "seatbelt"
    BWRAP = "bwrap"
    WEAK = "weak"


SandboxPolicy = Literal["strong_only", "allow_limited"]
POLICIES: tuple[str, ...] = ("strong_only", "allow_limited")
_policy: SandboxPolicy = "strong_only"

#: Shown in every production report that was made in limited mode (user text, Turkish).
LIMITED_WARNING_TR = (
    "Sınırlı kipte çalıştı: yapay zekânın yazdığı kod bu bilgisayarda kısıtsız dosya ve ağ "
    "erişimiyle çalıştı."
)


def get_sandbox_policy() -> SandboxPolicy:
    """What the user allows: ``strong_only`` (default) or ``allow_limited``."""
    return _policy


def set_sandbox_policy(policy: str) -> SandboxPolicy:
    """Set the process-wide policy. Only the user's own app may call this (daemon settings)."""
    global _policy
    if policy not in POLICIES:
        raise ValueError(f"sandbox policy must be one of {POLICIES}")
    _policy = policy  # type: ignore[assignment]
    return _policy


class SandboxUnavailable(RuntimeError):
    """Raised when a strong sandbox was required but the platform cannot provide one."""


@dataclass(frozen=True)
class SandboxLimits:
    timeout_s: float = 120.0
    memory_mb: int = 2048
    #: Child processes (whole tree, excluding the sandboxed process itself).
    max_children: int = 0
    #: Bytes of stdout and of stderr kept (the tail); the rest is counted and dropped.
    max_output_bytes: int = 64 * 1024
    #: Largest single file the process may write (RLIMIT_FSIZE).
    max_file_mb: int = 512
    #: Disk quota over everything the process may write (scratch + write dirs): total size
    #: (allocated blocks) and number of entries (files, directories, links). Polled, so a
    #: burst can overshoot by what is written within one poll interval; then the process
    #: group is killed.
    max_total_mb: int = 1024
    max_files: int = 2000


@dataclass(frozen=True)
class SandboxResult:
    returncode: int | None
    stdout: str
    stderr: str
    #: "timeout" | "memory" | "processes" | "disk" | None
    killed_for: str | None
    mode: SandboxMode
    duration_s: float
    output_truncated: bool = False
    peak_rss_mb: float = 0.0
    pid: int = 0

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and self.killed_for is None


# --------------------------------------------------------------------------- helpers


class _TailReader(threading.Thread):
    """Drains a pipe forever, keeping only the last ``limit`` bytes."""

    def __init__(self, stream, limit: int) -> None:
        super().__init__(daemon=True)
        self._stream = stream
        self._limit = limit
        self._chunks: deque[bytes] = deque()
        self._size = 0
        self.dropped = 0

    def run(self) -> None:
        try:
            while chunk := self._stream.read1(65536):
                self._chunks.append(chunk)
                self._size += len(chunk)
                while self._size > self._limit:
                    first = self._chunks[0]
                    excess = self._size - self._limit
                    if len(first) <= excess:
                        self._chunks.popleft()
                        self._size -= len(first)
                        self.dropped += len(first)
                    else:
                        self._chunks[0] = first[excess:]
                        self._size -= excess
                        self.dropped += excess
        except (OSError, ValueError):
            pass

    def text(self) -> str:
        return b"".join(self._chunks).decode("utf-8", errors="replace")


def _tree(pid: int) -> list[psutil.Process]:
    try:
        root = psutil.Process(pid)
        return [root, *root.children(recursive=True)]
    except psutil.Error:
        return []


def _disk_usage(roots: Sequence[Path], max_files: int) -> tuple[int, int]:
    """(allocated bytes, entry count) under ``roots``; never follows links, stops early.

    Counting stops once ``max_files`` is exceeded, so a directory bomb cannot stall the poll.
    """
    total = count = 0
    stack = [str(r) for r in roots]
    while stack:
        try:
            with os.scandir(stack.pop()) as it:
                for e in it:
                    count += 1
                    if count > max_files:
                        return total, count
                    try:
                        # Windows: the cached DirEntry size of a file being written is stale
                        st = os.lstat(e.path) if IS_WINDOWS else e.stat(follow_symlinks=False)
                        blocks = getattr(st, "st_blocks", None)  # absent on Windows
                        total += (
                            max(blocks * 512, 0)
                            if blocks is not None
                            else -(-st.st_size // 4096) * 4096
                        )
                        if e.is_dir(follow_symlinks=False):
                            stack.append(e.path)
                    except OSError:
                        pass
        except OSError:
            pass
    return total, count


def _kill_group(pgid: int, proc: subprocess.Popen, job: object | None = None) -> None:
    if job is not None:
        from cadai_core.backends import _winjob

        _winjob.terminate(job)
    for p in _tree(proc.pid):
        try:
            p.kill()
        except psutil.Error:
            pass
    if not IS_WINDOWS:
        try:
            os.killpg(pgid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:  # pragma: no cover - SIGKILL cannot be ignored
        pass


# A tiny launcher run before the sandbox starts: sets rlimits, then replaces itself with the
# real command. Used instead of preexec_fn, which is unsafe in a multi-threaded daemon.
_LAUNCHER = """
import os, sys
try:
    import resource
    cpu, fsize_mb, nproc = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (fsize_mb << 20, fsize_mb << 20))
    if cpu > 0:
        resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu + 5))
    # RLIMIT_NPROC is deliberately not set: it counts every process of the user, so a busy
    # machine would make even the first fork fail. The supervisor counts the tree instead.
except (ImportError, ValueError, OSError):
    pass
os.execv(sys.argv[4], sys.argv[4:])
"""


def _clean_env(scratch: Path, extra: Mapping[str, str] | None) -> dict[str, str]:
    if IS_WINDOWS:
        root = os.environ.get("SystemRoot", r"C:\Windows")
        env = {
            "SystemRoot": root,
            "windir": root,
            "PATH": os.path.join(root, "System32"),
            "USERPROFILE": str(scratch),
            "HOME": str(scratch),
            "TEMP": str(scratch),
            "TMP": str(scratch),
            "TMPDIR": str(scratch),
            "PYTHONUTF8": "1",
            "PYTHONIOENCODING": "utf-8",
        }
    else:
        env = {
            "PATH": "/usr/bin:/bin",
            "HOME": str(scratch),
            "TMPDIR": str(scratch),
            "LANG": "C.UTF-8",
        }
    env.update(
        {
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUNBUFFERED": "1",
            "OMP_NUM_THREADS": "4",
            "JOBLIB_MULTIPROCESSING": "0",
        }
    )
    if extra:
        env.update(extra)
    return env


def _q_raw(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _q(path: str | Path) -> str:
    """Quote a path for the SBPL profile language."""
    s = os.path.realpath(path)
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


# --------------------------------------------------------------------------- interface


class Sandbox(ABC):
    mode: SandboxMode
    #: Names of helper processes of the wrapper itself (not counted as the script's children).
    wrapper_names: tuple[str, ...] = ()
    #: Human-readable summary of what this mode does and does not stop.
    description: str

    def run(
        self,
        argv: Sequence[str],
        *,
        cwd: Path,
        write_dirs: Sequence[Path] = (),
        read_dirs: Sequence[Path] = (),
        limits: SandboxLimits | None = None,
        env: Mapping[str, str] | None = None,
    ) -> SandboxResult:
        """Run ``argv`` (argv[0] must be an absolute executable) and wait for it.

        ``cwd`` is also the scratch directory (HOME and TMPDIR) and is always writable.
        Never raises for the child's behaviour; raises only if it cannot be started.
        """
        limits = limits or SandboxLimits()
        cwd = Path(cwd).resolve()
        writes = [cwd, *(Path(d).resolve() for d in write_dirs)]
        reads = [Path(d).resolve() for d in read_dirs]
        command = self._wrap(list(argv), writes, reads, cwd, limits)
        if IS_WINDOWS:  # no rlimits and no exec(): the Job Object carries the limits
            launcher = command
        else:
            launcher = [
                sys.executable,
                "-I",
                "-S",
                "-c",
                _LAUNCHER,
                str(int(limits.timeout_s * 4) + 30),
                str(limits.max_file_mb),
                "0",
                *command,
            ]
        quota_roots = list(dict.fromkeys(writes))
        return _supervise(
            launcher,
            cwd,
            _clean_env(cwd, env),
            limits,
            self.mode,
            quota_roots,
            wrapper_names=self.wrapper_names,
        )

    @abstractmethod
    def _wrap(
        self,
        argv: list[str],
        writes: list[Path],
        reads: list[Path],
        cwd: Path,
        limits: SandboxLimits,
    ) -> list[str]: ...


def _is_platform_probe(p: psutil.Process) -> bool:
    """``cmd.exe /c ver``: what Python's ``platform`` module runs on Windows (some libraries call
    it while importing). Harmless and not the script's doing; any other child still counts."""
    cmd = [c.lower() for c in p.cmdline()]
    return p.name().lower() == "cmd.exe" and cmd[1:] == ["/c", "ver"]


def _count_children(procs: list[psutil.Process], wrapper_names: Sequence[str]) -> int:
    """Processes of the tree that are the script's own children (not the script itself, not
    the sandbox wrapper's helpers, not the venv launcher trampoline on Windows)."""
    root_args: list[str] | None = None
    if IS_WINDOWS and procs:
        # A venv's python.exe starts the real interpreter with the very same arguments (maybe
        # after one more leading element): that relaunch is part of the script itself.
        with contextlib.suppress(psutil.Error):
            root_args = procs[0].cmdline()[1:]
    n = 0
    for i, p in enumerate(procs):
        try:
            if p.name().lower() in wrapper_names:
                continue
            if IS_WINDOWS and _is_platform_probe(p):
                continue
            if (
                root_args is not None
                and i > 0
                and root_args
                and p.cmdline()[-len(root_args) :] == root_args
            ):
                continue
        except psutil.Error:
            continue
        n += 1
    return n - 1  # the script itself


def _confine_suspended(proc: subprocess.Popen, job: object) -> None:
    """Put the suspended child into its job, and only then let it run. If it cannot be put in
    (no limits, no tree kill), it is killed without ever having run and the error goes up."""
    from cadai_core.backends import _winjob

    try:
        _winjob.assign(job, proc)
    except BaseException:
        with contextlib.suppress(OSError, psutil.Error):
            proc.kill()
        with contextlib.suppress(subprocess.TimeoutExpired, OSError):
            proc.wait(timeout=10)
        _winjob.close(job)
        raise
    psutil.Process(proc.pid).resume()


def _describe(procs: list[psutil.Process]) -> list[tuple[int, str, list[str]]]:
    out = []
    for p in procs:
        try:
            out.append((p.pid, p.name(), p.cmdline()[:6]))
        except psutil.Error:
            pass
    return out


def _supervise(
    launcher: list[str],
    cwd: Path,
    env: dict[str, str],
    limits: SandboxLimits,
    mode: SandboxMode,
    quota_roots: Sequence[Path] = (),
    wrapper_names: Sequence[str] = (),
) -> SandboxResult:
    t0 = time.monotonic()
    job: object | None = None
    extra: dict = {"start_new_session": True}
    if IS_WINDOWS:
        import subprocess as sp

        from cadai_core.backends import _winjob

        job = _winjob.create_job(limits.memory_mb, limits.max_children, limits.timeout_s)
        extra = {
            "creationflags": sp.CREATE_NEW_PROCESS_GROUP | sp.CREATE_NO_WINDOW | 0x4  # SUSPENDED
        }
    proc = subprocess.Popen(
        launcher,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        close_fds=True,
        **extra,
    )
    pgid = proc.pid  # start_new_session makes the child its own group leader
    if job is not None:
        from cadai_core.backends import _winjob

        _confine_suspended(proc, job)
    out = _TailReader(proc.stdout, limits.max_output_bytes)
    err = _TailReader(proc.stderr, limits.max_output_bytes)
    out.start()
    err.start()
    killed_for: str | None = None
    peak = 0.0
    next_disk_check = 0.0
    try:
        while proc.poll() is None:
            if time.monotonic() - t0 > limits.timeout_s:
                killed_for = "timeout"
            else:
                procs = _tree(proc.pid)
                rss = 0.0
                for p in procs:
                    try:
                        rss += p.memory_info().rss
                    except psutil.Error:
                        pass
                peak = max(peak, rss / 2**20)
                # launcher + sandbox-exec are exec()'d in place, so the tree is the payload.
                if rss / 2**20 > limits.memory_mb:
                    killed_for = "memory"
                elif _count_children(procs, wrapper_names) > limits.max_children:
                    killed_for = "processes"
                    log.warning("process ceiling: %s", _describe(procs))
                elif quota_roots and time.monotonic() >= next_disk_check:
                    size, count = _disk_usage(quota_roots, limits.max_files)
                    if size > limits.max_total_mb << 20 or count > limits.max_files:
                        killed_for = "disk"
                    next_disk_check = time.monotonic() + 0.05
            if killed_for:
                _kill_group(pgid, proc, job)
                break
            time.sleep(0.02)
    finally:
        # Anything left in the group (also after a normal exit) is killed.
        if proc.poll() is None:  # pragma: no cover - only on unexpected exceptions
            _kill_group(pgid, proc, job)
        elif job is not None:
            from cadai_core.backends import _winjob

            _winjob.terminate(job)
        else:
            try:
                os.killpg(pgid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        out.join(timeout=5)
        err.join(timeout=5)
        if job is not None:
            from cadai_core.backends import _winjob

            _winjob.close(job)
    if killed_for is None and quota_roots:  # a short burst between two polls
        size, count = _disk_usage(quota_roots, limits.max_files)
        if size > limits.max_total_mb << 20 or count > limits.max_files:
            killed_for = "disk"
    return SandboxResult(
        returncode=proc.returncode,
        stdout=out.text(),
        stderr=err.text(),
        killed_for=killed_for,
        mode=mode,
        duration_s=time.monotonic() - t0,
        output_truncated=bool(out.dropped or err.dropped),
        peak_rss_mb=peak,
        pid=proc.pid,
    )


# --------------------------------------------------------------------------- weak mode


class WeakSandbox(Sandbox):
    mode = SandboxMode.WEAK
    #: Windows starts a console host for every console program: the system's, not the script's.
    wrapper_names = ("conhost.exe",) if IS_WINDOWS else ()
    description = (
        "WEAK: child-process limits only (timeout, memory, output cap, clean env). "
        "Does NOT block network, file or process access."
    )

    def __init__(self, reason: str = "") -> None:
        self.reason = reason

    def _wrap(self, argv, writes, reads, cwd, limits):
        return argv


# --------------------------------------------------------------------------- macOS


#: Reads the sandboxed process is allowed outside its own dirs, and why. Everything else
#: (home, /Volumes, /tmp, /private/var/db, /Library, /opt, /etc ...) is denied by default.
#: Still open on purpose, because the runtime cannot start or work without it:
#:  * file-read-metadata (stat/exists) of any path: path resolution of the interpreter and
#:    libraries needs it; file CONTENTS and directory LISTINGS stay denied.
#:  * /usr/lib, /System, /Library/Apple, /private/var/db/dyld, Cryptex OS image: dyld shared
#:    cache, libSystem and frameworks. /Library/Frameworks is NOT open.
#:  * the root directory listing "/" (top-level names): the dynamic loader aborts without it.
#:  * /Library/Fonts: build123d scans system font folders at import and prints a warning.
#:  * /private/etc/localtime and /private/var/db/timezone: libc time zone lookup.
#:  * /usr/share/zoneinfo, /usr/share/icu: time zone and ICU data.
_SYSTEM_READ_SUBPATHS = (
    "/usr/lib",
    "/usr/share/zoneinfo",
    "/usr/share/icu",
    "/System/Library",
    "/System/Cryptexes",
    "/System/Volumes/Preboot/Cryptexes",
    "/Library/Apple",
    "/Library/Fonts",
    "/private/var/db/dyld",
    "/private/var/db/timezone",
)
_SYSTEM_READ_LITERALS = (
    "/",  # dyld lists the root directory at start-up (top-level names only, not their content)
    "/private/etc/localtime",
    "/dev/null",
    "/dev/zero",
    "/dev/random",
    "/dev/urandom",
)
#: POSIX shared-memory names the runtime needs (none found necessary so far).
_SHM_NAME_PREFIXES: tuple[str, ...] = ()


class SeatbeltSandbox(Sandbox):
    mode = SandboxMode.SEATBELT
    description = (
        "SEATBELT: macOS kernel sandbox. No network, no fork/exec, no signals to others, "
        "writes only to the work dirs, reads only the runtime, system libraries and work dirs."
    )

    def _wrap(self, argv, writes, reads, cwd, limits):
        exe = argv[0]
        real_exe = os.path.realpath(exe)
        lines = [
            "(version 1)",
            "(deny default (with no-log))",
            # the one allowed program; fork stays denied, so nothing else can ever start
            f"(allow process-exec (literal {_q(exe)}) (literal {_q(real_exe)}))",
            # python.org framework builds: bin/python3 execs Resources/Python.app/.../Python
            *(f"(allow process-exec (literal {_q(p)}))" for p in _framework_app_binaries()),
            "(allow signal (target self))",
            # sysctl KERN_PROCARGS2 hands out argv + environment of any same-user process
            # (the parent's secrets), so only the harmless namespaces are readable.
            (
                '(allow sysctl-read (sysctl-name-prefix "hw.") (sysctl-name-prefix "kern.")'
                ' (sysctl-name-prefix "vm.") (sysctl-name-prefix "machdep.")'
                ' (sysctl-name-prefix "sysctl.") (sysctl-name-prefix "net."))'
            ),
            '(deny sysctl-read (sysctl-name-prefix "kern.proc"))',
            "(deny process-info*)",
            "(allow process-info-pidinfo (target self))",  # libnetwork aborts without it
            "(allow process-info-setcontrol (target self))",
            *(
                f"(allow ipc-posix-shm* (ipc-posix-name-prefix {_q_raw(n)}))"
                for n in _SHM_NAME_PREFIXES
            ),
            "(allow file-read-metadata)",
            *(f"(allow file-read* (subpath {_q(p)}))" for p in _SYSTEM_READ_SUBPATHS),
            *(f"(allow file-read* (literal {_q(p)}))" for p in _SYSTEM_READ_LITERALS),
            *(f"(allow file-read* (subpath {_q(p)}))" for p in _python_read_roots()),
            *(f"(allow file-read* (subpath {_q(p)}))" for p in [*reads, *writes]),
            *(f"(allow file-write* (subpath {_q(p)}))" for p in writes),
            '(allow file-write* (literal "/dev/null") (literal "/dev/dtracehelper"))',
        ]
        profile = "\n".join(lines)
        return [SANDBOX_EXEC, "-p", profile, *argv]


def _framework_app_binaries() -> list[str]:
    found = []
    for root in {sys.base_prefix, sys.exec_prefix, os.path.realpath(sys.executable)}:
        for p in Path(root).glob("Resources/Python.app/Contents/MacOS/Python"):
            found.append(str(p))
    return sorted(set(found))


def _python_read_roots() -> list[Path]:
    roots = {Path(sys.prefix), Path(sys.base_prefix), Path(sys.exec_prefix)}
    # a frozen binary: sys.executable is the app itself, its folder holds the runtime
    roots.add(Path(sys.executable).resolve().parent)
    # Needed so the worker modules (and only they) can be imported.
    roots.add(Path(__file__).resolve().parent)
    return sorted(Path(os.path.realpath(r)) for r in roots)


def _python_alias_roots() -> list[str]:
    """Prefix directories named by each hop of the symlink chain behind ``sys.executable``."""
    out: list[str] = []
    path = sys.executable
    for _ in range(8):
        if not os.path.islink(path):
            break
        target = os.readlink(path)
        if not os.path.isabs(target):
            target = os.path.join(os.path.dirname(path), target)
        target = os.path.normpath(target)
        out.append(os.path.dirname(os.path.dirname(target)))
        path = target
    return [p for p in dict.fromkeys(out) if os.path.isdir(p)]


def _seatbelt_usable() -> bool:
    if sys.platform != "darwin" or not os.access(SANDBOX_EXEC, os.X_OK):
        return False
    with tempfile.TemporaryDirectory() as d:
        try:
            r = subprocess.run(
                [SANDBOX_EXEC, "-p", "(version 1)(allow default)", "/usr/bin/true"],
                cwd=d,
                capture_output=True,
                check=False,
                timeout=15,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
    return r.returncode == 0


# --------------------------------------------------------------------------- Linux (bubblewrap)

#: Runs INSIDE the namespaces, first thing: installs a seccomp filter (irrevocable, inherited by
#: every thread and child) and then runs the script in this very interpreter. The one exec of
#: the interpreter has already happened by then, so exec can be denied from here on.
#: Denied (EPERM): fork, vfork, clone without CLONE_THREAD (so no processes and no new
#: namespaces), execve/execveat, kill (the pid space is already isolated; this also stops
#: ``kill(0)``/``killpg`` games), unshare, setns, mount, pivot_root, ptrace. clone3 answers
#: ENOSYS (glibc then falls back to clone, which is filtered). Threads keep working.
_SECCOMP_SHIM = r"""
import ctypes, os, platform, runpy, struct, sys
ARCH = {
    "x86_64": (0xC000003E, dict(fork=57, vfork=58, clone=56, execve=59, execveat=322, kill=62,
        clone3=435, unshare=272, setns=308, mount=165, pivot_root=155, ptrace=101,
        io_uring_setup=425, io_uring_enter=426, io_uring_register=427, bpf=321,
        userfaultfd=323, keyctl=250, add_key=248, request_key=249, perf_event_open=298,
        process_vm_readv=310, process_vm_writev=311)),
    "aarch64": (0xC00000B7, dict(clone=220, execve=221, execveat=281, kill=129,
        clone3=435, unshare=97, setns=268, mount=40, pivot_root=41, ptrace=117,
        io_uring_setup=425, io_uring_enter=426, io_uring_register=427, bpf=280,
        userfaultfd=282, keyctl=219, add_key=217, request_key=218, perf_event_open=241,
        process_vm_readv=270, process_vm_writev=271)),
}
m = platform.machine()
if m not in ARCH:
    sys.stderr.write("seccomp-shim: unsupported architecture " + m + "\n")
    os._exit(97)
audit, nr = ARCH[m]
EPERM, ENOSYS = 1, 38
ALLOW = 0x7FFF0000
KILL = 0x80000000
def ins(code, k, jt=0, jf=0):
    return struct.pack("HBBI", code, jt, jf, k)
LD, JEQ, JSET, RET = 0x20, 0x15, 0x45, 0x06
# x32 ABI (x86-64 number space | 0x40000000) would slip past every number below: refuse it
prog = [ins(LD, 4), ins(JEQ, audit, 1, 0), ins(RET, KILL), ins(LD, 0),
        ins(0x35, 0x40000000, 0, 1), ins(RET, KILL)]
for name in ("fork", "vfork", "execve", "execveat", "kill", "unshare", "setns", "mount",
             "pivot_root", "ptrace", "io_uring_setup", "io_uring_enter", "io_uring_register",
             "bpf", "userfaultfd", "keyctl", "add_key", "request_key", "perf_event_open",
             "process_vm_readv", "process_vm_writev"):
    if name in nr:
        prog += [ins(JEQ, nr[name], 0, 1), ins(RET, 0x00050000 | EPERM)]
prog += [ins(JEQ, nr["clone3"], 0, 1), ins(RET, 0x00050000 | ENOSYS)]
prog += [ins(JEQ, nr["clone"], 0, 4), ins(LD, 16), ins(JSET, 0x10000, 1, 0),
         ins(RET, 0x00050000 | EPERM), ins(RET, ALLOW), ins(RET, ALLOW)]
buf = ctypes.create_string_buffer(b"".join(prog))
class Fprog(ctypes.Structure):
    _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.c_void_p)]
fp = Fprog(len(prog), ctypes.cast(buf, ctypes.c_void_p))
libc = ctypes.CDLL(None, use_errno=True)
if libc.prctl(38, 1, 0, 0, 0) != 0 or libc.prctl(22, 2, ctypes.byref(fp)) != 0:
    sys.stderr.write("seccomp-shim: cannot install filter, errno %d\n" % ctypes.get_errno())
    os._exit(98)
# prove it to the parent: the kernel itself says the filter is active, and only then a marker
# carrying the parent's one-time token is written (the token is removed from the environment so
# the script cannot read it)
token = os.environ.pop("CADAI_SECCOMP_TOKEN", "")
try:
    active = any(ln.split()[:2] == ["Seccomp:", "2"] for ln in open("/proc/self/status"))
except OSError:
    active = False
if not active or not token:
    sys.stderr.write("seccomp-shim: filter not confirmed active\n")
    os._exit(99)
with open(".seccomp_ok", "w") as _f:
    _f.write(token)
"""

_SECCOMP_RUN = """
script = sys.argv[1]
sys.argv = sys.argv[1:]
runpy.run_path(script, run_name="__main__")
"""


def seccomp_active() -> bool:
    """Does the kernel report a seccomp filter on this process (``Seccomp: 2``)?"""
    try:
        with open("/proc/self/status", encoding="ascii", errors="replace") as f:
            return any(ln.split()[:2] == ["Seccomp:", "2"] for ln in f)
    except OSError:
        return False


def install_seccomp_filter() -> None:
    """For a packaged worker that is not the default Python command: install the same filter
    in this process, check that the kernel reports it, and leave the parent's marker. The bwrap
    sandbox asks for it by putting a one-time ``CADAI_SECCOMP_TOKEN`` in the environment; the
    parent refuses the result of a run that did not leave the marker."""
    exec(_SECCOMP_SHIM, {"__name__": "cadai_seccomp"})  # noqa: S102 - our own constant


#: What a Linux sandbox may read of the system. usrmerge symlinks (/bin -> usr/bin) are kept.
_LINUX_SYSTEM_DIRS = ("/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/libx32")
_LINUX_SYSTEM_FILES = ("/etc/ld.so.cache", "/etc/ld.so.conf", "/etc/localtime")
_LINUX_SYSTEM_TREES = ("/etc/fonts", "/etc/alternatives")


class BwrapSandbox(Sandbox):
    mode = SandboxMode.BWRAP
    wrapper_names = ("bwrap",)
    description = (
        "BWRAP: Linux namespaces + seccomp. No network, no fork/exec, no signals to others, "
        "writes only to the work dirs, reads only the runtime, system libraries and work dirs."
    )

    def __init__(self, exe: str) -> None:
        self.exe = exe
        self._local = threading.local()

    def _token(self) -> str:
        return getattr(self._local, "token", "")

    def run(self, argv, *, cwd, write_dirs=(), read_dirs=(), limits=None, env=None):
        """Like :meth:`Sandbox.run`, but the result is only accepted if the worker proved, in
        this very run, that its seccomp filter was active before it touched untrusted code
        (marker file with a one-time token). No proof means ``killed_for == "seccomp"``."""
        cwd = Path(cwd).resolve()
        token = secrets.token_hex(16)
        marker = cwd / ".seccomp_ok"
        marker.unlink(missing_ok=True)
        self._local.token = token
        try:
            result = super().run(
                argv, cwd=cwd, write_dirs=write_dirs, read_dirs=read_dirs, limits=limits, env=env
            )
        finally:
            self._local.token = ""
        try:
            proven = marker.read_text(encoding="ascii") == token
        except (OSError, ValueError):
            proven = False
        marker.unlink(missing_ok=True)
        if not proven and result.killed_for is None:
            result = dataclasses.replace(
                result,
                killed_for="seccomp",
                stderr=(result.stderr + "\nthe seccomp filter was not confirmed active").strip(),
            )
        return result

    def _wrap(self, argv, writes, reads, cwd, limits):
        args = [
            self.exe,
            "--unshare-all",  # user, ipc, pid, net, uts, cgroup: no network, own pid space
            "--die-with-parent",
            "--new-session",
            "--cap-drop",
            "ALL",
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--setenv",
            "CADAI_SECCOMP_TOKEN",
            self._token(),
        ]
        bound: list[str] = []
        for d in _LINUX_SYSTEM_DIRS:
            if os.path.islink(d):
                args += ["--symlink", os.readlink(d), d]
            elif os.path.isdir(d):
                args += ["--ro-bind", d, d]
                bound.append(d)
                if d == "/usr" and os.path.isdir("/usr/local"):
                    # locally installed software and its data: not part of the runtime; hidden
                    # (an empty read-only directory; a Python under /usr/local is bound back below)
                    args += ["--tmpfs", "/usr/local", "--chmod", "0111", "/usr/local"]
                    args += ["--remount-ro", "/usr/local"]
        for f in _LINUX_SYSTEM_FILES:
            if os.path.isfile(f):
                args += ["--ro-bind", f, f]
                bound.append(f)
        for t in _LINUX_SYSTEM_TREES:
            if os.path.isdir(t):
                args += ["--ro-bind", t, t]
                bound.append(t)
        ro = [*_python_read_roots(), *reads]
        pairs = {(str(Path(os.path.realpath(x))), str(Path(os.path.realpath(x)))) for x in ro}
        # The venv's python is a symlink to an absolute path that may itself run through
        # another symlink (uv: ``cpython-3.12-linux-x86_64`` -> ``cpython-3.12.12-...``): the
        # name the link uses must exist inside as well.
        for alias in _python_alias_roots():
            pairs.add((os.path.realpath(alias), alias))
        for src, dst in sorted(pairs):
            args += ["--ro-bind", src, dst]
            bound.append(dst)
        for p in dict.fromkeys(str(Path(os.path.realpath(x))) for x in writes):
            args += ["--bind", p, p]
            bound.append(p)
        # Directories that exist only to hold a mount point: traversable but not listable
        # (like the Seatbelt profile: metadata yes, listings no).
        parents: set[str] = set()
        for b in bound:
            for anc in Path(b).parents:
                a = str(anc)
                if a != "/":
                    parents.add(a)
        under_bound = [b.rstrip("/") + "/" for b in bound]
        for a in sorted(parents):
            if a in bound or any((a + "/").startswith(u) for u in under_bound):
                continue
            args += ["--chmod", "0111", a]
        args += ["--remount-ro", "/", "--chdir", str(cwd), "--"]
        argv = list(argv)
        if (
            len(argv) >= 3
            and os.path.realpath(argv[0]) == os.path.realpath(sys.executable)
            and argv[1] == "-I"
            and not argv[2].startswith("-")
        ):
            argv = [argv[0], "-I", "-c", _SECCOMP_SHIM + _SECCOMP_RUN, *argv[2:]]
        return [*args, *argv]


#: ``(result, expires_at)``: a working bwrap is remembered for good, a missing or broken one only
#: for a minute, so installing it (or turning user namespaces on) needs no restart.
_bwrap_cache: dict[str, tuple[tuple[str | None, str], float]] = {}
BWRAP_RETRY_S = 60.0
#: Where bubblewrap is looked for. Not ``PATH``: a program the daemon's environment could
#: shadow must not become the thing that confines untrusted code.
BWRAP_DIRS = "/usr/bin:/bin:/usr/local/bin"


def _bwrap_probe() -> tuple[str | None, str]:
    """(path of a working bwrap, "") or (None, reason). Runs a real sandbox once and checks
    that the namespaces came up, the seccomp filter is confirmed active and fork is blocked;
    when a custom worker command is configured, that command is run through bwrap as well."""
    hit = _bwrap_cache.get("r")
    if hit is not None and time.monotonic() < hit[1]:
        return hit[0]
    result = _bwrap_probe_uncached()
    _bwrap_cache["r"] = (result, float("inf") if result[0] else time.monotonic() + BWRAP_RETRY_S)
    return result


def _bwrap_probe_uncached() -> tuple[str | None, str]:
    exe = shutil.which("bwrap", path=BWRAP_DIRS)
    if sys.platform != "linux":
        return (None, f"bubblewrap is Linux only (this is {sys.platform})")
    if exe is None:
        return (None, "bubblewrap (bwrap) is not installed")
    with tempfile.TemporaryDirectory() as d:
        scratch = Path(d).resolve()
        (scratch / "p.py").write_text(
            "import os\nprint('probe-ok')\n"
            "try:\n    os.fork(); print('probe-fork-allowed')\n"
            "except OSError:\n    print('probe-fork-blocked')\n",
            encoding="utf-8",
        )
        limits = SandboxLimits(timeout_s=30, max_children=0)
        try:
            r = BwrapSandbox(exe).run(
                [sys.executable, "-I", "p.py"], cwd=scratch, limits=limits
            )
        except OSError as exc:
            return (None, f"bwrap could not be started: {exc}")
        if not ("probe-ok" in r.stdout and "probe-fork-blocked" in r.stdout):
            tail = (r.stderr.strip() or r.stdout.strip() or "no output")[-300:]
            return (None, f"bwrap is installed but does not work here: {tail}")
        if os.environ.get(WORKER_COMMAND_ENV):
            # the packaged worker must install and prove its own filter: run it on a job it
            # rejects; what matters is the marker, not the result
            custom = scratch / "custom"
            custom.mkdir()
            (custom / "job.json").write_text('{"task": "probe"}', encoding="utf-8")
            try:
                argv = worker_command()
                rc = BwrapSandbox(exe).run(
                    argv, cwd=custom, read_dirs=[Path(argv[0]).resolve().parent], limits=limits
                )
            except (OSError, ValueError) as exc:
                return (None, f"the configured worker command cannot be probed: {exc}")
            if rc.killed_for == "seccomp":
                return (None, "the configured worker command does not install the seccomp filter")
    return (exe, "")


# --------------------------------------------------------------------------- selection


@dataclass(frozen=True)
class SandboxStatus:
    """What this machine can do, for the app to show (``/v1/settings``) and for messages."""

    #: Strong mode available ("seatbelt" | "bwrap") or None.
    strong_mode: str | None
    #: Why there is none (English, technical) and what to do (Turkish, for the user).
    reason: str = ""
    hint_tr: str = ""

    @property
    def strong(self) -> bool:
        return self.strong_mode is not None


def _linux_hint(reason: str) -> str:
    if "not installed" in reason:
        return (
            "Güçlü sandbox için bubblewrap kurun (Debian/Ubuntu: 'sudo apt install bubblewrap'; "
            "Fedora: 'sudo dnf install bubblewrap'). Kurulamıyorsanız uygulamadan 'Sınırlı kip'i "
            "bilinçli olarak açabilirsiniz (yapay zekânın kodu kısıtsız dosya ve ağ erişimiyle "
            "çalışır)."
        )
    hint = "bubblewrap kurulu ama bu sistemde çalışmıyor (kullanıcı ad alanları kapalı olabilir). "
    try:
        with open("/proc/sys/kernel/apparmor_restrict_unprivileged_userns", encoding="ascii") as f:
            if f.read().strip() == "1":
                hint += (
                    "Ubuntu 24.04 ve sonrasında AppArmor kullanıcı ad alanlarını kısıtlar: "
                    "'sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0' ya da "
                    "bwrap için bir AppArmor profili ekleyin. "
                )
    except OSError:
        pass
    return hint + (
        "Ayrıca 'sysctl kernel.unprivileged_userns_clone' ve 'user.max_user_namespaces' "
        "değerlerini kontrol edin (Docker içinde --security-opt seccomp/apparmor ayarı gerekir). "
        "Çözülemezse 'Sınırlı kip' bilinçli olarak açılabilir."
    )


def sandbox_status() -> SandboxStatus:
    if _seatbelt_usable():
        return SandboxStatus("seatbelt")
    if sys.platform == "darwin":
        return SandboxStatus(
            None,
            "sandbox-exec is not usable",
            "macOS sandbox-exec çalışmıyor; 'Sınırlı kip' bilinçli olarak açılabilir.",
        )
    if sys.platform.startswith("linux"):
        exe, reason = _bwrap_probe()
        if exe:
            return SandboxStatus("bwrap")
        return SandboxStatus(None, reason, _linux_hint(reason))
    return SandboxStatus(
        None,
        f"no kernel sandbox is implemented on {sys.platform}",
        "Windows'ta güçlü sandbox yok. Yapay zekânın kodunu çalıştırmak için uygulamadan "
        "'Sınırlı kip'i bilinçli olarak açmalısınız: kod bu bilgisayarda kısıtsız dosya ve ağ "
        "erişimiyle çalışır (yalnızca süre, bellek ve süreç sayısı sınırlanır).",
    )


_cached: dict[bool, Sandbox] = {}


def default_sandbox(require_strong: bool = False) -> Sandbox:
    """Best sandbox for this platform. Weak mode is logged, never silent."""
    if require_strong in _cached:
        return _cached[require_strong]
    st = sandbox_status()
    if st.strong_mode == "seatbelt":
        sb: Sandbox = SeatbeltSandbox()
    elif st.strong_mode == "bwrap":
        sb = BwrapSandbox(_bwrap_probe()[0] or "bwrap")
    else:
        reason = st.reason or f"no kernel sandbox implemented/usable on {sys.platform}"
        if require_strong:
            raise SandboxUnavailable(reason)
        log.warning("running model code in WEAK sandbox: %s", reason)
        sb = WeakSandbox(reason)
    _cached[require_strong] = sb
    return sb


def _main() -> int:
    """``python -m cadai_core.backends.sandbox``: what would the line use on this machine?"""
    st = sandbox_status()
    print(f"platform: {sys.platform}")
    print(f"strong sandbox: {st.strong_mode or 'NONE'}")
    if not st.strong:
        print(f"reason: {st.reason}")
        print(f"hint: {st.hint_tr}")
    return 0


if __name__ == "__main__":
    sys.exit(_main())
