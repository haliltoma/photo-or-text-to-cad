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
* ``SandboxMode.WEAK`` (Linux, Windows, or macOS without ``sandbox-exec``): only child-process
  limits (own process group, wall-clock timeout, RSS polling, rlimits, output cap, clean
  environment). It does NOT stop network, file or process access. ``default_sandbox`` logs a
  warning and ``require_strong=True`` raises :class:`SandboxUnavailable` instead.

Every mode also gives: wall-clock timeout, disk quota (size and entry count of scratch +
write dirs), memory ceiling (RSS of the whole process tree is
polled; kernels on macOS do not enforce RLIMIT_AS), process-count ceiling, bounded
stdout/stderr (tail kept), and the whole process group killed on any breach.
"""

from __future__ import annotations

import logging
import os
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

import psutil

log = logging.getLogger(__name__)

SANDBOX_EXEC = "/usr/bin/sandbox-exec"


class SandboxMode(StrEnum):
    SEATBELT = "seatbelt"
    WEAK = "weak"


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
                        st = e.stat(follow_symlinks=False)
                        total += max(st.st_blocks * 512, 0)
                        if e.is_dir(follow_symlinks=False):
                            stack.append(e.path)
                    except OSError:
                        pass
        except OSError:
            pass
    return total, count


def _kill_group(pgid: int, proc: subprocess.Popen) -> None:
    for p in _tree(proc.pid):
        try:
            p.kill()
        except psutil.Error:
            pass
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
    if nproc > 0 and sys.platform.startswith("linux"):
        resource.setrlimit(resource.RLIMIT_NPROC, (nproc, nproc))
except (ImportError, ValueError, OSError):
    pass
os.execv(sys.argv[4], sys.argv[4:])
"""


def _clean_env(scratch: Path, extra: Mapping[str, str] | None) -> dict[str, str]:
    env = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(scratch),
        "TMPDIR": str(scratch),
        "LANG": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUNBUFFERED": "1",
        "OMP_NUM_THREADS": "4",
        "JOBLIB_MULTIPROCESSING": "0",
    }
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
        launcher = [
            sys.executable,
            "-I",
            "-S",
            "-c",
            _LAUNCHER,
            str(int(limits.timeout_s * 4) + 30),
            str(limits.max_file_mb),
            str(limits.max_children + 1 if self.mode is SandboxMode.WEAK else 0),
            *command,
        ]
        quota_roots = list(dict.fromkeys(writes))
        return _supervise(launcher, cwd, _clean_env(cwd, env), limits, self.mode, quota_roots)

    @abstractmethod
    def _wrap(
        self,
        argv: list[str],
        writes: list[Path],
        reads: list[Path],
        cwd: Path,
        limits: SandboxLimits,
    ) -> list[str]: ...


def _supervise(
    launcher: list[str],
    cwd: Path,
    env: dict[str, str],
    limits: SandboxLimits,
    mode: SandboxMode,
    quota_roots: Sequence[Path] = (),
) -> SandboxResult:
    t0 = time.monotonic()
    proc = subprocess.Popen(
        launcher,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
        close_fds=True,
    )
    pgid = proc.pid  # start_new_session makes the child its own group leader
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
                elif len(procs) - 1 > limits.max_children:
                    killed_for = "processes"
                elif quota_roots and time.monotonic() >= next_disk_check:
                    size, count = _disk_usage(quota_roots, limits.max_files)
                    if size > limits.max_total_mb << 20 or count > limits.max_files:
                        killed_for = "disk"
                    next_disk_check = time.monotonic() + 0.05
            if killed_for:
                _kill_group(pgid, proc)
                break
            time.sleep(0.02)
    finally:
        # Anything left in the group (also after a normal exit) is killed.
        if proc.poll() is None:  # pragma: no cover - only on unexpected exceptions
            _kill_group(pgid, proc)
        else:
            try:
                os.killpg(pgid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        out.join(timeout=5)
        err.join(timeout=5)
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


def _python_read_roots() -> list[Path]:
    roots = {Path(sys.prefix), Path(sys.base_prefix), Path(sys.exec_prefix)}
    # Needed so the worker modules (and only they) can be imported.
    roots.add(Path(__file__).resolve().parent)
    return sorted(Path(os.path.realpath(r)) for r in roots)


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


_cached: dict[bool, Sandbox] = {}


def default_sandbox(require_strong: bool = False) -> Sandbox:
    """Best sandbox for this platform. Weak mode is logged, never silent."""
    if require_strong in _cached:
        return _cached[require_strong]
    if _seatbelt_usable():
        sb: Sandbox = SeatbeltSandbox()
    else:
        reason = f"no kernel sandbox implemented/usable on {sys.platform}"
        if require_strong:
            raise SandboxUnavailable(reason)
        log.warning("running model code in WEAK sandbox: %s", reason)
        sb = WeakSandbox(reason)
    _cached[require_strong] = sb
    return sb
