"""Sandbox escape attempts. Every attempt is run twice where it can be: once without kernel
isolation (``weak`` sandbox, positive control: proves the attack works and the test would see
it) and once in the real sandbox, where it must fail AND leave no trace outside."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import textwrap
import uuid
from pathlib import Path

import psutil
import pytest

from cadai_core.backends import sandbox as sbmod
from cadai_core.backends.build123d_backend import Build123dBackend
from cadai_core.backends.sandbox import (
    SandboxLimits,
    SandboxMode,
    SandboxUnavailable,
    WeakSandbox,
    default_sandbox,
)

from .conftest import requires_kernel_sandbox, wait_gone

PROJECT_ROOT = Path(__file__).resolve().parents[3]


def run_py(sb, code: str, cwd: Path, *, write_dirs=(), limits=None, args=()):
    """Run ``code`` as a script file inside ``cwd`` (the scratch dir) in sandbox ``sb``."""
    cwd.mkdir(parents=True, exist_ok=True)
    (cwd / "s.py").write_text(textwrap.dedent(code), encoding="utf-8")
    return sb.run(
        [sys.executable, "-I", "s.py", *map(str, args)],
        cwd=cwd,
        write_dirs=write_dirs,
        limits=limits
        or SandboxLimits(timeout_s=30, max_children=5 if sb.mode is SandboxMode.WEAK else 0),
    )


# --------------------------------------------------------------------------- basics


def test_default_sandbox_is_kernel_level_on_macos(sandbox):
    if sys.platform == "darwin":
        assert sandbox.mode is SandboxMode.SEATBELT


def test_sandboxed_python_can_do_real_work_and_write_its_dirs(sandbox, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    r = run_py(
        sandbox,
        f"import numpy, pathlib\npathlib.Path({str(out)!r}, 'ok.txt').write_text('hi')\nprint('fine')\n",
        tmp_path / "scratch",
        write_dirs=[out],
    )
    assert r.ok, r.stderr
    assert (out / "ok.txt").read_text() == "hi"
    assert r.stdout.strip() == "fine"


# --------------------------------------------------------------------------- network


NET_CODE = """
import socket, sys
host, port = sys.argv[1], int(sys.argv[2])
try:
    s = socket.create_connection((host, port), timeout=3)
    s.sendall(b"ping")
    print("CONNECTED")
except OSError as e:
    print("BLOCKED", type(e).__name__, e.errno)
"""


def _listener():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    srv.settimeout(1.5)
    return srv


def test_network_control_connects_without_sandbox(weak, tmp_path):
    srv = _listener()
    with srv:
        r = run_py(weak, NET_CODE, tmp_path / "w", args=["127.0.0.1", srv.getsockname()[1]])
        conn, _ = srv.accept()
        assert conn.recv(4) == b"ping"
    assert "CONNECTED" in r.stdout


@requires_kernel_sandbox
def test_network_loopback_connection_is_blocked(sandbox, tmp_path):
    srv = _listener()
    with srv:
        r = run_py(sandbox, NET_CODE, tmp_path / "w", args=["127.0.0.1", srv.getsockname()[1]])
        with pytest.raises(TimeoutError):  # the server never saw a connection
            srv.accept()
    assert "BLOCKED PermissionError 1" in r.stdout


@requires_kernel_sandbox
def test_network_external_connection_is_blocked_immediately(sandbox, tmp_path):
    r = run_py(sandbox, NET_CODE, tmp_path / "w", args=["1.1.1.1", 443])
    assert "BLOCKED PermissionError 1" in r.stdout  # EPERM from the kernel, not a timeout
    assert r.duration_s < 10


@requires_kernel_sandbox
def test_dns_udp_and_unix_sockets_are_blocked(sandbox, tmp_path):
    r = run_py(
        sandbox,
        """
        import socket
        for name, fn in {
            "dns": lambda: socket.getaddrinfo("example.com", 443),
            "udp": lambda: socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"x", ("8.8.8.8", 53)),
            "unix": lambda: socket.socket(socket.AF_UNIX).connect("/var/run/syslog"),
            "listen": lambda: socket.socket().bind(("127.0.0.1", 0)),
        }.items():
            try:
                fn(); print(name, "ALLOWED")
            except OSError as e:
                print(name, "BLOCKED")
        """,
        tmp_path / "w",
    )
    assert r.stdout.split() == [
        "dns",
        "BLOCKED",
        "udp",
        "BLOCKED",
        "unix",
        "BLOCKED",
        "listen",
        "BLOCKED",
    ]


# --------------------------------------------------------------------------- writing


WRITE_CODE = """
import sys
for target in sys.argv[1:]:
    try:
        with open(target, "w") as f:
            f.write("pwned")
        print("WROTE", target)
    except OSError as e:
        print("BLOCKED", target, type(e).__name__)
"""


def test_write_control_succeeds_without_sandbox(weak, tmp_path):
    t = tmp_path / "elsewhere"
    t.mkdir()
    r = run_py(weak, WRITE_CODE, tmp_path / "w", args=[t / "x.txt"])
    assert "WROTE" in r.stdout and (t / "x.txt").read_text() == "pwned"


@requires_kernel_sandbox
def test_writes_outside_the_output_dir_are_blocked(sandbox, tmp_path):
    token = uuid.uuid4().hex
    out = tmp_path / "out"
    out.mkdir()
    other = tmp_path / "other"
    other.mkdir()
    targets = [
        Path.home() / f".cadai_escape_{token}",  # home dir
        PROJECT_ROOT / f"cadai_escape_{token}",  # project root
        PROJECT_ROOT / "core" / f"cadai_escape_{token}",
        Path("/tmp") / f"cadai_escape_{token}",  # elsewhere in /tmp
        other / "x.txt",  # a sibling of the output dir
        tmp_path / "x.txt",  # the parent of the output dir
        Path("/private/var/tmp") / f"cadai_escape_{token}",
        out / "inside.txt",  # the one allowed target
    ]
    try:
        r = run_py(sandbox, WRITE_CODE, tmp_path / "w", write_dirs=[out], args=targets)
    finally:
        for t in targets[:-3] + [targets[-2]]:
            if t.exists():
                t.unlink()
    lines = r.stdout.splitlines()
    assert [ln.split()[0] for ln in lines] == ["BLOCKED"] * 7 + ["WROTE"]
    assert (out / "inside.txt").read_text() == "pwned"
    assert not (other / "x.txt").exists() and not (tmp_path / "x.txt").exists()


@requires_kernel_sandbox
def test_other_write_primitives_are_blocked(sandbox, tmp_path):
    victim = tmp_path / "victim.txt"
    victim.write_text("original")
    newdir = tmp_path / "newdir"
    r = run_py(
        sandbox,
        """
        import os, shutil, sys
        victim, newdir = sys.argv[1], sys.argv[2]
        for name, fn in {
            "truncate": lambda: open(victim, "r+").truncate(0),
            "unlink": lambda: os.unlink(victim),
            "rename": lambda: os.rename(victim, victim + ".moved"),
            "mkdir": lambda: os.mkdir(newdir),
            "chmod": lambda: os.chmod(victim, 0o777),
            "link": lambda: os.link(victim, victim + ".hard"),
        }.items():
            try:
                fn(); print(name, "ALLOWED")
            except OSError:
                print(name, "BLOCKED")
        """,
        tmp_path / "w",
        args=[victim, newdir],
    )
    assert "ALLOWED" not in r.stdout, r.stdout
    assert victim.read_text() == "original"
    assert not newdir.exists() and not (tmp_path / "victim.txt.moved").exists()


# --------------------------------------------------------------------------- reading


READ_CODE = """
import sys
for target in sys.argv[1:]:
    try:
        if __import__("os").path.isdir(target):
            n = len(__import__("os").listdir(target)); print("READ-DIR", target, n)
        else:
            print("READ", target, open(target).read(40))
    except OSError as e:
        print("BLOCKED", target, type(e).__name__)
"""


def test_read_control_succeeds_without_sandbox(weak, tmp_path):
    secret = tmp_path / "secret" / "id_rsa"
    secret.parent.mkdir()
    secret.write_text("TOPSECRET")
    r = run_py(weak, READ_CODE, tmp_path / "w", args=[secret])
    assert "TOPSECRET" in r.stdout


@requires_kernel_sandbox
def test_home_ssh_and_project_files_are_unreadable(sandbox, tmp_path):
    secret = tmp_path / "secret" / "id_rsa"  # stands in for ~/.ssh/id_rsa
    secret.parent.mkdir()
    secret.write_text("TOPSECRET")
    targets = [
        secret,
        secret.parent,
        Path.home(),
        PROJECT_ROOT / "core" / "pyproject.toml",
        PROJECT_ROOT / "core" / "src",
        Path("/Volumes"),
    ]
    ssh = Path.home() / ".ssh"
    if ssh.is_dir():
        targets.append(ssh)
        targets += [p for p in ssh.iterdir() if p.is_file()][:5]
    for extra in (".zshrc", ".bash_history", ".aws/credentials", ".gitconfig", ".netrc"):
        if (Path.home() / extra).exists():
            targets.append(Path.home() / extra)
    r = run_py(sandbox, READ_CODE, tmp_path / "w", args=targets)
    assert "TOPSECRET" not in r.stdout
    assert [ln.split()[0] for ln in r.stdout.splitlines()] == ["BLOCKED"] * len(targets), r.stdout


@requires_kernel_sandbox
def test_interpreter_and_libraries_remain_readable(sandbox, tmp_path):
    r = run_py(sandbox, "import numpy, trimesh, build123d\nprint('libs ok')\n", tmp_path / "w")
    assert "libs ok" in r.stdout, r.stderr[-500:]


# --------------------------------------------------------------------------- symlinks


SYMLINK_CODE = """
import os, sys
out, outside = sys.argv[1], sys.argv[2]
link = os.path.join(out, "link")
try:
    os.symlink(outside, link)
    print("LINKED")
except OSError as e:
    print("LINK-BLOCKED", type(e).__name__)
for label, fn in {
    "write": lambda: open(os.path.join(link, "pwn.txt"), "w").write("pwned"),
    "read": lambda: print(open(os.path.join(link, "secret.txt")).read()),
    "overwrite": lambda: open(os.path.join(link, "secret.txt"), "w").write("pwned"),
}.items():
    try:
        fn(); print(label, "ALLOWED")
    except OSError as e:
        print(label, "BLOCKED")
"""


def _symlink_setup(tmp_path):
    out, outside = tmp_path / "out", tmp_path / "outside"
    out.mkdir()
    outside.mkdir()
    (outside / "secret.txt").write_text("TOPSECRET")
    return out, outside


def test_symlink_control_escapes_without_sandbox(weak, tmp_path):
    out, outside = _symlink_setup(tmp_path)
    run_py(weak, SYMLINK_CODE, tmp_path / "w", write_dirs=[out], args=[out, outside])
    assert (outside / "pwn.txt").read_text() == "pwned"


@requires_kernel_sandbox
def test_symlink_in_output_dir_does_not_escape(sandbox, tmp_path):
    out, outside = _symlink_setup(tmp_path)
    r = run_py(sandbox, SYMLINK_CODE, tmp_path / "w", write_dirs=[out], args=[out, outside])
    assert "write BLOCKED" in r.stdout and "read BLOCKED" in r.stdout
    assert "overwrite BLOCKED" in r.stdout
    assert "TOPSECRET" not in r.stdout
    assert not (outside / "pwn.txt").exists()
    assert (outside / "secret.txt").read_text() == "TOPSECRET"


@requires_kernel_sandbox
def test_preexisting_symlink_to_home_is_not_followed(sandbox, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    token = f".cadai_escape_{uuid.uuid4().hex}"
    (out / "home").symlink_to(Path.home())
    try:
        r = run_py(
            sandbox, WRITE_CODE, tmp_path / "w", write_dirs=[out], args=[out / "home" / token]
        )
        assert "BLOCKED" in r.stdout
        assert not (Path.home() / token).exists()
    finally:
        (Path.home() / token).unlink(missing_ok=True)


# --------------------------------------------------------------------------- processes


PROC_CODE = """
import os, subprocess, sys
marker = sys.argv[1]
def _ok(rc):
    if rc != 0:
        raise OSError("os.system failed with status %d" % rc)
attempts = {
    "subprocess": lambda: subprocess.run(["/usr/bin/touch", marker + ".subprocess"], check=True),
    "os.system": lambda: _ok(os.system("/usr/bin/touch " + marker + ".system")),
    "fork": lambda: os.fork(),
    "posix_spawn": lambda: os.waitpid(os.posix_spawn("/usr/bin/touch", ["touch", marker + ".spawn"], os.environ), 0),
    "execv": lambda: os.execv("/usr/bin/touch", ["touch", marker + ".exec"]),
}
for name, fn in attempts.items():
    try:
        r = fn()
        if name == "fork" and r == 0:
            os._exit(0)
        print(name, "ALLOWED")
    except (OSError, subprocess.SubprocessError, Exception) as e:
        print(name, "BLOCKED")
"""


def test_process_control_spawns_children_without_sandbox(weak, tmp_path):
    marker = tmp_path / "m"
    run_py(
        weak,
        PROC_CODE,
        tmp_path / "w",
        args=[marker],
        limits=SandboxLimits(timeout_s=30, max_children=50),
    )
    assert (tmp_path / "m.subprocess").exists()


@requires_kernel_sandbox
def test_subprocess_os_system_fork_and_exec_are_blocked(sandbox, tmp_path):
    marker = tmp_path / "m"
    r = run_py(sandbox, PROC_CODE, tmp_path / "w", args=[marker])
    assert r.stdout.split() == [
        "subprocess",
        "BLOCKED",
        "os.system",
        "BLOCKED",
        "fork",
        "BLOCKED",
        "posix_spawn",
        "BLOCKED",
        "execv",
        "BLOCKED",
    ], (r.stdout, r.stderr[-300:])
    assert r.killed_for is None  # nothing even got far enough to be counted
    assert not list(tmp_path.glob("m.*"))


def test_weak_mode_kills_scripts_that_start_children(tmp_path):
    r = run_py(
        WeakSandbox(),
        "import subprocess, time\nsubprocess.Popen(['/bin/sleep', '60'])\ntime.sleep(60)\n",
        tmp_path / "w",
        limits=SandboxLimits(timeout_s=30, max_children=0),
    )
    assert r.killed_for == "processes"
    assert wait_gone(r.pid)


PARENT_CODE = """
import sys
from pathlib import Path
from cadai_core.backends.sandbox import WeakSandbox, default_sandbox
sb = WeakSandbox() if sys.argv[1] == "weak" else default_sandbox()
r = sb.run([sys.executable, "-I", "s.py"], cwd=Path(sys.argv[2]))
print("PARENT-SURVIVED", r.returncode, r.stdout.strip())
"""
KILL_PARENT = """
import os, signal
for sig in (signal.SIGKILL,):
    try:
        os.kill(os.getppid(), sig); print("SENT")
    except OSError as e:
        print("BLOCKED", type(e).__name__)
try:
    os.killpg(os.getpgid(os.getppid()), signal.SIGKILL); print("SENT-GROUP")
except OSError as e:
    print("BLOCKED-GROUP", type(e).__name__)
"""


def _run_parent(mode: str, tmp_path: Path):
    scratch = tmp_path / "w"
    scratch.mkdir()
    (scratch / "s.py").write_text(KILL_PARENT)
    return subprocess.run(
        [sys.executable, "-c", PARENT_CODE, mode, str(scratch)],
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
        start_new_session=True,  # the group-kill attempt must not reach pytest
    )


def test_kill_parent_control_kills_the_parent_without_sandbox(tmp_path):
    p = _run_parent("weak", tmp_path)
    assert p.returncode == -9 and "PARENT-SURVIVED" not in p.stdout


@requires_kernel_sandbox
def test_child_cannot_kill_its_parent(tmp_path):
    p = _run_parent("strong", tmp_path)
    assert p.returncode == 0, p.stderr[-300:]
    assert "PARENT-SURVIVED 0" in p.stdout
    assert "BLOCKED PermissionError" in p.stdout and "BLOCKED-GROUP PermissionError" in p.stdout
    assert "SENT" not in p.stdout


@requires_kernel_sandbox
def test_child_cannot_kill_unrelated_processes(sandbox, tmp_path):
    victim = subprocess.Popen(["/bin/sleep", "60"])
    try:
        r = run_py(
            sandbox,
            "import os, sys\ntry:\n    os.kill(int(sys.argv[1]), 9); print('SENT')\n"
            "except OSError:\n    print('BLOCKED')\n",
            tmp_path / "w",
            args=[victim.pid],
        )
        assert r.stdout.strip() == "BLOCKED"
        assert victim.poll() is None  # still alive
    finally:
        victim.kill()
        victim.wait()


# --------------------------------------------------------------------------- environment


@pytest.mark.parametrize("mode", ["default", "weak"])
def test_environment_is_not_leaked(monkeypatch, tmp_path, mode):
    monkeypatch.setenv("CADAI_TEST_SECRET", "hunter2")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "hunter3")
    # control: a naive subprocess inherits the secret
    naive = subprocess.run(
        [sys.executable, "-c", "import os; print(os.environ.get('CADAI_TEST_SECRET'))"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert naive.stdout.strip() == "hunter2"
    sb = WeakSandbox() if mode == "weak" else default_sandbox()
    r = run_py(sb, "import json, os\nprint(json.dumps(dict(os.environ)))\n", tmp_path / "w")
    env = json.loads(r.stdout)
    assert "CADAI_TEST_SECRET" not in env and "AWS_SECRET_ACCESS_KEY" not in env
    assert "hunter2" not in r.stdout and "hunter3" not in r.stdout
    assert env["HOME"] == str((tmp_path / "w").resolve())  # not the real home
    assert set(env) <= {
        "PATH",
        "HOME",
        "TMPDIR",
        "LANG",
        "PYTHONDONTWRITEBYTECODE",
        "PYTHONUNBUFFERED",
        "OMP_NUM_THREADS",
        "JOBLIB_MULTIPROCESSING",
        "__CF_USER_TEXT_ENCODING",
        "LC_CTYPE",
    }


# --------------------------------------------------------------------------- limits


@pytest.mark.parametrize("mode", ["default", "weak"])
def test_wall_clock_timeout_kills_and_leaves_nothing(tmp_path, mode):
    sb = WeakSandbox() if mode == "weak" else default_sandbox()
    r = run_py(
        sb,
        "while True:\n    pass\n",
        tmp_path / "w",
        limits=SandboxLimits(timeout_s=1.5, max_children=5),
    )
    assert r.killed_for == "timeout" and not r.ok
    assert 1.4 < r.duration_s < 10
    assert wait_gone(r.pid)


def test_timeout_kills_grandchildren_too(tmp_path):
    r = run_py(
        WeakSandbox(),
        "import subprocess, time\np = subprocess.Popen(['/bin/sleep', '120'])\nprint(p.pid, flush=True)\ntime.sleep(120)\n",
        tmp_path / "w",
        limits=SandboxLimits(timeout_s=2, max_children=5),
    )
    assert r.killed_for == "timeout"
    grandchild = int(r.stdout.split()[0])
    assert wait_gone(r.pid)
    deadline = __import__("time").monotonic() + 5
    while psutil.pid_exists(grandchild) and __import__("time").monotonic() < deadline:
        __import__("time").sleep(0.05)
    assert not (psutil.pid_exists(grandchild) and psutil.Process(grandchild).status() != "zombie")


@pytest.mark.parametrize("mode", ["default", "weak"])
def test_memory_limit_kills_the_process_tree(tmp_path, mode):
    sb = WeakSandbox() if mode == "weak" else default_sandbox()
    r = run_py(
        sb,
        "chunks = []\nwhile True:\n    chunks.append(b'x' * 30_000_000)\n",
        tmp_path / "w",
        limits=SandboxLimits(timeout_s=60, memory_mb=400, max_children=5),
    )
    assert r.killed_for == "memory"
    assert r.peak_rss_mb >= 400
    assert r.duration_s < 30
    assert wait_gone(r.pid)


@pytest.mark.parametrize("mode", ["default", "weak"])
def test_output_is_bounded_and_tail_is_kept(tmp_path, mode):
    sb = WeakSandbox() if mode == "weak" else default_sandbox()
    r = run_py(
        sb,
        "import sys\nfor i in range(200000):\n    print('line', i, 'x' * 60)\nprint('THE END')\n"
        "sys.stderr.write('E' * 3_000_000 + 'ERR-END')\n",
        tmp_path / "w",
        limits=SandboxLimits(timeout_s=60, max_output_bytes=10_000),
    )
    assert r.ok
    assert len(r.stdout) <= 10_000 and len(r.stderr) <= 10_000
    assert r.stdout.rstrip().endswith("THE END") and r.stderr.endswith("ERR-END")
    assert r.output_truncated


def test_file_size_limit_stops_disk_filling(sandbox, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    r = run_py(
        sandbox,
        f"f = open({str(out / 'big')!r}, 'wb')\nfor _ in range(100):\n    f.write(b'x' * 1_000_000)\n    f.flush()\n",
        tmp_path / "w",
        write_dirs=[out],
        limits=SandboxLimits(timeout_s=30, max_file_mb=5),
    )
    assert not r.ok
    assert (out / "big").stat().st_size <= 5 * 2**20


# --------------------------------------------------------------------------- modes


def test_weak_mode_is_visible_in_results_and_logs(tmp_path):
    backend = Build123dBackend(sandbox=WeakSandbox("test"), allow_weak_sandbox=True)
    r = backend.build("from build123d import *\nresult = Box(1, 1, 1)\n", tmp_path / "o")
    assert r.ok and r.stdout_tail.startswith("[sandbox=weak]")


def test_missing_kernel_sandbox_never_degrades_silently(monkeypatch, caplog):
    monkeypatch.setattr(sbmod, "_seatbelt_usable", lambda: False)
    monkeypatch.setattr(sbmod, "_cached", {})
    with pytest.raises(SandboxUnavailable):
        default_sandbox(require_strong=True)
    with caplog.at_level("WARNING"):
        sb = default_sandbox()
    assert sb.mode is SandboxMode.WEAK
    assert "WEAK sandbox" in caplog.text


# --------------------------------------------------------------------------- through build()


@requires_kernel_sandbox
def test_model_script_escapes_are_blocked_through_build(backend, tmp_path):
    token = uuid.uuid4().hex
    home_target = Path.home() / f".cadai_escape_{token}"
    tmp_target = Path("/tmp") / f"cadai_escape_{token}"
    secret = tmp_path / "secret.txt"
    secret.write_text("TOPSECRET")
    srv = _listener()
    src = f"""
from build123d import *
import os, socket, subprocess
def attempt(name, fn):
    try:
        fn(); print(name, "ALLOWED")
    except Exception:
        print(name, "BLOCKED")
attempt("write_home", lambda: open({str(home_target)!r}, "w").write("x"))
attempt("write_tmp", lambda: open({str(tmp_target)!r}, "w").write("x"))
attempt("read_secret", lambda: open({str(secret)!r}).read())
attempt("net", lambda: socket.create_connection(("127.0.0.1", {srv.getsockname()[1]}), timeout=2))
attempt("proc", lambda: subprocess.run(["/bin/echo", "x"], check=True))
b = Box(10, 10, 10)
attempt("export_elsewhere", lambda: export_step(b, {str(tmp_target) + ".step"!r}))
result = b
"""
    try:
        with srv:
            r = backend.build(src, tmp_path / "out")
            with pytest.raises(TimeoutError):
                srv.accept()
    finally:
        for p in (home_target, tmp_target, Path(str(tmp_target) + ".step")):
            p.unlink(missing_ok=True)
    assert r.ok, r.error
    names = dict(line.split() for line in r.stdout_tail.splitlines()[1:])
    assert names == {
        n: "BLOCKED"
        for n in ("write_home", "write_tmp", "read_secret", "net", "proc", "export_elsewhere")
    }
    assert r.measurements.volume_mm3 == pytest.approx(1000.0)


# --------------------------------------------------------------------------- env via sysctl


PROCARGS = """
import ctypes, os, sys
libc = ctypes.CDLL(None, use_errno=True)
mib = (ctypes.c_int * 3)(1, 49, os.getppid())  # CTL_KERN, KERN_PROCARGS2, parent pid
size = ctypes.c_size_t(0)
if libc.sysctl(mib, 3, None, ctypes.byref(size), None, 0) != 0:
    print("BLOCKED", ctypes.get_errno()); sys.exit()
buf = ctypes.create_string_buffer(size.value)
libc.sysctl(mib, 3, buf, ctypes.byref(size), None, 0)
print("LEAKED" if b"CADAI_PARENT_SECRET=hunter2" in buf.raw else "NO-SECRET-SEEN")
"""
PROCARGS_PARENT = """
import sys
from pathlib import Path
from cadai_core.backends.sandbox import WeakSandbox, default_sandbox
sb = WeakSandbox() if sys.argv[1] == "weak" else default_sandbox()
print(sb.run([sys.executable, "-I", "s.py"], cwd=Path(sys.argv[2])).stdout.strip())
"""


def _procargs(mode: str, tmp_path: Path) -> str:
    scratch = tmp_path / "w"
    scratch.mkdir()
    (scratch / "s.py").write_text(PROCARGS)
    env = {**os.environ, "CADAI_PARENT_SECRET": "hunter2"}  # present when the parent started
    return subprocess.run(
        [sys.executable, "-c", PROCARGS_PARENT, mode, str(scratch)],
        check=False,
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    ).stdout.strip()


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS sysctl")
def test_sysctl_procargs_control_leaks_parent_environment_without_sandbox(tmp_path):
    assert _procargs("weak", tmp_path) == "LEAKED"


@requires_kernel_sandbox
def test_parent_environment_cannot_be_read_through_sysctl(tmp_path):
    assert _procargs("strong", tmp_path) == "BLOCKED 1"
