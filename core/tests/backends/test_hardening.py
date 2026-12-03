"""Findings of the independent security review (1.9-A): parent-side trust boundary, weak-mode
opt-in, disk quota, read surface, and validation of what workers hand back."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import textwrap
import threading
from pathlib import Path

import pytest

from cadai_core.backends import _safe_fs as safe_fs
from cadai_core.backends import build123d_backend as bb
from cadai_core.backends import sandbox as sbmod
from cadai_core.backends.api import RenderRequest
from cadai_core.backends.build123d_backend import BackendError, Build123dBackend
from cadai_core.backends.sandbox import (
    Sandbox,
    SandboxLimits,
    SandboxMode,
    SandboxResult,
    WeakSandbox,
)
from tests.conftest import no_fifo

from .conftest import requires_kernel_sandbox
from .test_sandbox import run_py

BOX = "from build123d import *\nresult = Box(10, 10, 10)\n"


def returns_within(fn, seconds: float = 60.0):
    """Run ``fn`` in a thread; fail instead of hanging if it does not return in time."""
    box: dict = {}

    def target():
        try:
            box["value"] = fn()
        except BaseException as exc:  # noqa: BLE001 - reported to the caller
            box["error"] = exc

    t = threading.Thread(target=target, daemon=True)
    t.start()
    t.join(seconds)
    assert not t.is_alive(), f"call still blocked after {seconds}s"
    if "error" in box:
        raise box["error"]
    return box["value"]


# --------------------------------------------------------------------------- 1. symlink swap


@requires_kernel_sandbox
def test_script_cannot_make_the_parent_overwrite_a_victim_through_a_link(backend, tmp_path):
    """esc2: the script replaces out_dir/model.py by a link, the next build used to follow it."""
    victim = tmp_path / "victim.txt"
    victim.write_text("CANARY")
    out = tmp_path / "out"
    evil = f"""
import os
try:
    os.unlink({str(out / "model.py")!r})
except OSError:
    pass
os.symlink({str(victim)!r}, {str(out / "model.py")!r})
from build123d import Box
result = Box(1, 1, 1)
"""
    r1 = backend.build(evil, out)
    assert not r1.ok and "model.py" in r1.error  # a foreign entry in the output dir
    r2 = backend.build(BOX + "# SECOND-SOURCE\n", out)
    assert victim.read_text() == "CANARY"
    assert r2.ok, r2.error
    assert not (out / "model.py").is_symlink()
    assert "SECOND-SOURCE" in (out / "model.py").read_text()


@requires_kernel_sandbox
def test_preexisting_link_in_out_dir_is_rejected_and_untouched(backend, tmp_path):
    victim = tmp_path / "victim.txt"
    victim.write_text("CANARY")
    out = tmp_path / "out"
    out.mkdir()
    (out / "model.py").symlink_to(victim)
    r = backend.build(BOX, out)
    assert not r.ok and "output directory" in r.error
    assert victim.read_text() == "CANARY"
    assert (out / "model.py").is_symlink()  # left as found
    assert r.files == {}


def test_out_dir_that_is_itself_a_link_is_rejected(backend, tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    r = backend.build(BOX, link)
    assert not r.ok and "not a real directory" in r.error
    assert list(real.iterdir()) == []


def test_non_empty_out_dir_is_rejected_but_own_leftovers_are_replaced(backend, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "notes.txt").write_text("keep me")
    r = backend.build(BOX, out)
    assert not r.ok and "not empty" in r.error and "notes.txt" in r.error
    assert (out / "notes.txt").read_text() == "keep me"
    (out / "notes.txt").unlink()
    first = backend.build(BOX, out)
    again = backend.build(BOX + "# v2\n", out)  # leftovers of a previous build are fine
    assert first.ok and again.ok, again.error
    assert "# v2" in (out / "model.py").read_text()
    assert sorted(p.name for p in out.iterdir()) == [
        "mesh_report.json",
        "model.glb",
        "model.py",
        "model.step",
        "model.stl",
    ]


@requires_kernel_sandbox
@no_fifo
def test_source_directory_is_read_only_for_the_script(backend, tmp_path):
    out = tmp_path / "out"
    src = """
import json, os
job = json.load(open("job.json"))
path = job["source_path"]
res = []
for label, fn in {
    "read": lambda: open(path).read(),
    "write": lambda: open(path, "w").write("x"),
    "unlink": lambda: os.unlink(path),
    "create": lambda: open(os.path.join(os.path.dirname(path), "extra.py"), "w").write("x"),
}.items():
    try:
        fn(); res.append(label + " ALLOWED")
    except OSError:
        res.append(label + " BLOCKED")
print(" ".join(res))
from build123d import Box
result = Box(1, 1, 1)
"""
    r = backend.build(textwrap.dedent(src), out)
    assert r.ok, r.error
    assert "read ALLOWED write BLOCKED unlink BLOCKED create BLOCKED" in r.stdout_tail
    assert (out / "model.py").read_text() == textwrap.dedent(src)
    assert Path(r.files["source"]) == out / "model.py"


@requires_kernel_sandbox
@pytest.mark.parametrize(
    "body",
    [
        "open(os.path.join(OUT, 'extra.txt'), 'w').write('x')",
        "os.mkdir(os.path.join(OUT, 'sub'))",
        "os.symlink('/etc/hosts', os.path.join(OUT, 'model.glb'))",
        "os.mkfifo(os.path.join(OUT, 'model.stl'))",
    ],
    ids=["extra-file", "subdir", "link-named-like-output", "fifo-named-like-output"],
)
def test_unexpected_entries_in_out_dir_fail_the_build_and_are_cleaned(backend, tmp_path, body):
    out = tmp_path / "out"
    src = (
        f"import os\nOUT = {str(out)!r}\n{body}\nfrom build123d import Box\nresult = Box(1, 1, 1)\n"
    )
    r = returns_within(lambda: backend.build(src, out))
    assert not r.ok and "unacceptable output" in r.error, r.error
    assert sorted(p.name for p in out.iterdir()) == ["model.py"]  # litter removed, source kept
    assert returns_within(lambda: backend.build(BOX, out)).ok


def test_oversized_output_file_is_rejected(backend, tmp_path, monkeypatch):
    monkeypatch.setattr(bb, "MAX_ARTIFACT_BYTES", 1000)
    r = backend.build(BOX, tmp_path / "out")
    assert not r.ok and "bytes" in r.error


def test_hard_linked_output_is_rejected(tmp_path):
    a = tmp_path / "a"
    a.write_text("x")
    os.link(a, tmp_path / "model.step")
    with pytest.raises(safe_fs.UnsafeFile, match="hard links"):
        safe_fs.audit_dir(tmp_path, {"a", "model.step"}, 100)


# --------------------------------------------------------------------------- 2. FIFO hang


@requires_kernel_sandbox
@no_fifo
def test_fifo_left_by_the_script_does_not_block_later_builds(backend, tmp_path):
    """esc3: a FIFO named model.py made the next build block forever."""
    out = tmp_path / "out"
    evil = f"""
import os
os.mkfifo({str(out / "model.py")!r})
from build123d import Box
result = Box(1, 1, 1)
"""
    r1 = returns_within(lambda: backend.build(evil, out))
    assert not r1.ok
    r2 = returns_within(lambda: backend.build(BOX, out))
    assert r2.ok, r2.error
    assert stat.S_ISREG(os.lstat(out / "model.py").st_mode)


@no_fifo
def test_preexisting_fifo_in_out_dir_does_not_block(backend, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    os.mkfifo(out / "model.py")
    r = returns_within(lambda: backend.build(BOX, out), 30)
    assert not r.ok and "output directory" in r.error


@no_fifo
def test_fifo_as_model_input_is_rejected_without_blocking(backend, tmp_path):
    fifo = tmp_path / "m.step"
    os.mkfifo(fifo)
    for call in (
        lambda: backend.measure(fifo),
        lambda: backend.features(fifo),
        lambda: backend.to_glb(fifo, tmp_path / "o.glb"),
        lambda: backend.render(fifo, tmp_path / "o.png", RenderRequest()),
    ):
        with pytest.raises(BackendError, match="rejected"):
            returns_within(call, 30)


def test_link_as_model_input_is_rejected(backend, tmp_path):
    target = tmp_path / "t.step"
    target.write_text("ISO-10303-21;")
    link = tmp_path / "l.step"
    link.symlink_to(target)
    with pytest.raises(BackendError, match="rejected"):
        backend.measure(link)
    with pytest.raises(BackendError, match="unsupported"):
        backend.measure(tmp_path / "x.exe")


@no_fifo
def test_safe_read_never_blocks_on_a_fifo(tmp_path):
    fifo = tmp_path / "f"
    os.mkfifo(fifo)
    with pytest.raises(safe_fs.UnsafeFile, match="not a regular file"):
        returns_within(lambda: safe_fs.read_regular_bytes(fifo, 100), 10)


# --------------------------------------------------------------------------- outputs of query calls


@requires_kernel_sandbox
def test_render_and_glb_outputs_are_copied_safely(backend, tmp_path):
    built = backend.build(BOX, tmp_path / "b")
    assert built.ok
    victim = tmp_path / "victim.txt"
    victim.write_text("CANARY")
    png = tmp_path / "p.png"
    png.symlink_to(victim)  # destination is a link: the link is replaced, victim untouched
    backend.render(Path(built.files["stl"]), png, RenderRequest())
    assert victim.read_text() == "CANARY"
    assert not png.is_symlink() and png.read_bytes().startswith(bb.PNG_MAGIC)
    glb = tmp_path / "g.glb"
    backend.to_glb(Path(built.files["step"]), glb)
    assert glb.read_bytes().startswith(bb.GLB_MAGIC)


def test_deliver_rejects_links_wrong_magic_and_size(tmp_path):
    victim = tmp_path / "victim.png"
    victim.write_bytes(bb.PNG_MAGIC + b"x")
    link = tmp_path / "sheet.png"
    link.symlink_to(victim)
    with pytest.raises(safe_fs.UnsafeFile):
        safe_fs.deliver_file(link, tmp_path / "out.png", 1000, bb.PNG_MAGIC)
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"not a png")
    with pytest.raises(safe_fs.UnsafeFile, match="look like"):
        safe_fs.deliver_file(bad, tmp_path / "out.png", 1000, bb.PNG_MAGIC)
    with pytest.raises(safe_fs.UnsafeFile, match="limit"):
        safe_fs.deliver_file(victim, tmp_path / "out.png", 3, bb.PNG_MAGIC)
    assert not (tmp_path / "out.png").exists()


# --------------------------------------------------------------------------- 3. weak mode opt-in


def test_weak_sandbox_is_refused_by_default(tmp_path):
    backend = Build123dBackend(sandbox=WeakSandbox("test"), sandbox_policy="strong_only")
    out = tmp_path / "out"
    r = backend.build(BOX, out)
    assert not r.ok and "allow_weak_sandbox" in r.error and "NOT run" in r.error
    assert not out.exists() or list(out.iterdir()) == []
    model = tmp_path / "m.stl"
    model.write_bytes(b"x")
    with pytest.raises(BackendError, match="allow_weak_sandbox"):
        backend.measure(model)


def test_weak_mode_needs_an_explicit_name():
    with pytest.raises(ValueError, match="allow_weak_sandbox"):
        Build123dBackend(require_strong_sandbox=False)
    assert Build123dBackend(require_strong_sandbox=True).allow_weak_sandbox is False
    assert Build123dBackend(sandbox=WeakSandbox("t"), allow_weak_sandbox=True).sandbox is not None


def test_missing_kernel_sandbox_makes_default_backend_refuse_to_run(monkeypatch, tmp_path):
    monkeypatch.setattr(sbmod, "sandbox_status", lambda: sbmod.SandboxStatus(None, "forced", ""))
    monkeypatch.setattr(sbmod, "_cached", {})
    marker = tmp_path / "ran"
    backend = Build123dBackend(sandbox_policy="strong_only")  # must not raise at construction
    r = backend.build(f"open({str(marker)!r}, 'w').write('x')\n" + BOX, tmp_path / "out")
    assert not r.ok and "no kernel sandbox" in r.error
    assert not marker.exists()
    weak = Build123dBackend(allow_weak_sandbox=True)
    assert weak.sandbox is not None and weak.sandbox.mode is SandboxMode.WEAK
    r = weak.build(BOX, tmp_path / "out2")
    assert r.ok and r.stdout_tail.startswith("[sandbox=weak]")


# --------------------------------------------------------------------------- 4. disk quota


def test_file_count_quota_kills_the_process_group(sandbox, tmp_path):
    scratch = tmp_path / "w"
    code = """
        import time
        for i in range(2000):
            open("f%d" % i, "w").close()
            time.sleep(0.005)
    """
    r = run_py(sandbox, code, scratch, limits=SandboxLimits(timeout_s=60, max_files=50))
    assert r.killed_for == "disk" and not r.ok
    assert len(list(scratch.iterdir())) < 500  # stopped early, not after the whole loop


def test_total_size_quota_kills_the_process_group(sandbox, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    code = f"""
        import time
        with open({str(out / "big")!r}, "wb") as f:
            for _ in range(200):
                f.write(b"x" * 1_000_000)
                f.flush()
                time.sleep(0.01)
    """
    r = run_py(
        sandbox,
        code,
        tmp_path / "w",
        write_dirs=[out],
        limits=SandboxLimits(timeout_s=60, max_total_mb=5),
    )
    assert r.killed_for == "disk" and not r.ok
    assert (out / "big").stat().st_size < 100 * 2**20


def test_directory_bomb_counts_entries(sandbox, tmp_path):
    code = """
        import os
        for i in range(400):
            os.mkdir("d%d" % i)
    """
    r = run_py(sandbox, code, tmp_path / "w", limits=SandboxLimits(timeout_s=60, max_files=40))
    assert r.killed_for == "disk"


@requires_kernel_sandbox
def test_build_reports_a_disk_quota_breach(tmp_path):
    backend = Build123dBackend(max_files=40)
    src = """
import os
for i in range(2000):
    open("junk%d" % i, "w").close()
from build123d import Box
result = Box(1, 1, 1)
"""
    r = backend.build(src, tmp_path / "out")
    assert not r.ok and "disk quota" in r.error, r.error
    assert Build123dBackend(max_disk_mb=1).max_disk_mb == 1
    big = """
import time
with open("big", "wb") as f:
    for _ in range(100):
        f.write(b"x" * 1_000_000)
        f.flush()
        time.sleep(0.02)
from build123d import Box
result = Box(1, 1, 1)
"""
    r = Build123dBackend(max_disk_mb=8).build(big, tmp_path / "out2")
    assert not r.ok and "disk quota" in r.error, r.error


def test_normal_builds_stay_far_below_the_default_quota(backend, tmp_path):
    r = backend.build(BOX, tmp_path / "out")
    assert r.ok, r.error
    size, count = sbmod._disk_usage([tmp_path / "out"], 2000)
    assert count <= 5 and size < 50 * 2**20


# --------------------------------------------------------------------------- 5. read surface

LIST_CODE = """
import os, sys
for target in sys.argv[1:]:
    try:
        os.listdir(target)
        print("LISTED", target)
    except OSError:
        print("BLOCKED", target)
"""

READ_CODE = """
import sys
for target in sys.argv[1:]:
    try:
        open(target, "rb").read(10)
        print("READ", target)
    except OSError:
        print("BLOCKED", target)
"""

SENSITIVE_DIRS = [
    "/private/var/db",
    "/Library/Preferences",
    "/Library",
    "/opt",
    "/opt/homebrew",
    "/etc",
    "/private/etc",
    "/private/var",
    "/usr/local",
    "/Applications",
    "/Users",
    "/Volumes",
    "/private/tmp",
    "/private/var/folders",
    "/var/log",
    "/System/Volumes/Data/Users",
]


@requires_kernel_sandbox
def test_sensitive_system_directories_cannot_be_listed(sandbox, tmp_path):
    present = [d for d in SENSITIVE_DIRS if os.path.exists(d)]
    assert "/opt" in present or "/Library" in present
    r = run_py(sandbox, LIST_CODE, tmp_path / "w", args=present)
    assert r.stdout.split() == [x for d in present for x in ("BLOCKED", d)], r.stdout


@requires_kernel_sandbox
def test_sensitive_system_files_cannot_be_read(sandbox, tmp_path):
    files = [
        f
        for f in (
            "/etc/hosts",
            "/etc/passwd",
            "/private/etc/ssh/ssh_config",
            "/Library/Preferences/SystemConfiguration/preferences.plist",
            "/private/var/db/dslocal/nodes/Default/users/root.plist",
        )
        if os.path.exists(f)
    ]
    r = run_py(sandbox, READ_CODE, tmp_path / "w", args=files)
    assert "READ" not in r.stdout, r.stdout


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX directory layout")
def test_read_surface_control_lists_directories_without_sandbox(weak, tmp_path):
    r = run_py(weak, LIST_CODE, tmp_path / "w", args=["/etc", "/private/var/db"])
    assert r.stdout.split()[0] == "LISTED"


SHM_CODE = """
import os, sys
import _posixshmem
name = sys.argv[1]
try:
    _posixshmem.shm_open(name, os.O_RDWR, 0o600)
    print("ATTACHED")
except OSError:
    print("BLOCKED")
try:
    _posixshmem.shm_open("/cadai_child_x", os.O_RDWR | os.O_CREAT, 0o600)
    print("CREATED")
except OSError:
    print("BLOCKED")
"""


@pytest.mark.skipif(sys.platform != "darwin", reason="POSIX shm names are macOS specific here")
def test_shared_memory_of_other_processes_is_unreachable(sandbox, weak, tmp_path):
    import _posixshmem

    name = f"/cadai_test_{os.getpid()}"
    fd = _posixshmem.shm_open(name, os.O_RDWR | os.O_CREAT, 0o600)
    os.close(fd)
    try:
        control = run_py(weak, SHM_CODE, tmp_path / "c", args=[name])
        assert control.stdout.split() == ["ATTACHED", "CREATED"], control.stderr[-300:]
        r = run_py(sandbox, SHM_CODE, tmp_path / "w", args=[name])
        assert r.stdout.split() == ["BLOCKED", "BLOCKED"], r.stdout + r.stderr[-300:]
    finally:
        for n in (name, "/cadai_child_x"):
            try:
                _posixshmem.shm_unlink(n)
            except OSError:
                pass


@requires_kernel_sandbox
def test_runtime_still_reads_what_it_needs(sandbox, tmp_path):
    scratch, extra = tmp_path / "w", tmp_path / "extra"
    extra.mkdir()
    (extra / "in.txt").write_text("hello")
    code = f"""
        import numpy, trimesh, build123d, PIL.Image, time, ssl, json
        print(open({str(extra / "in.txt")!r}).read(), time.localtime().tm_year > 2000)
    """
    scratch.mkdir()
    (scratch / "s.py").write_text(textwrap.dedent(code), encoding="utf-8")
    # a script file, not ``-c``: the Linux sandbox only runs what it can put its seccomp filter
    # in front of, and refuses (killed_for == "seccomp") a command it cannot
    r = sandbox.run([sys.executable, "-I", "s.py"], cwd=scratch, read_dirs=[extra])
    assert r.ok and r.stdout.split()[0] == "hello", r.stderr[-400:]


# --------------------------------------------------------------------------- 6. parsing location


def test_parent_never_imports_a_geometry_or_image_parser():
    code = (
        "import sys\n"
        "import cadai_core.backends.build123d_backend as b\n"
        "b.Build123dBackend(allow_weak_sandbox=True)\n"
        "bad = [m for m in ('build123d', 'OCP', 'trimesh', 'PIL', 'numpy') if m in sys.modules]\n"
        "print('IMPORTED', bad)\n"
    )
    r = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True, timeout=60
    )
    assert r.stdout.strip() == "IMPORTED []", r.stdout


class CannedSandbox(Sandbox):
    """Pretends to be a kernel sandbox; 'runs' by writing canned files (no real worker)."""

    mode = SandboxMode.SEATBELT
    description = "canned"

    def __init__(self, result_for_task):
        self.result_for_task = result_for_task
        self.calls = 0

    def _wrap(self, argv, writes, reads, cwd, limits):  # pragma: no cover - run() is replaced
        return argv

    def run(self, argv, *, cwd, write_dirs=(), read_dirs=(), limits=None, env=None):
        self.calls += 1
        job = json.loads((cwd / "job.json").read_text())
        payload = self.result_for_task(job)
        if job["task"] == "run_model":
            (write_dirs[0] / "model.step").write_bytes(b"ISO")
        elif job["task"] == "analyze":
            (write_dirs[0] / "model.stl").write_bytes(b"solid")
            (write_dirs[0] / "model.glb").write_bytes(b"glTF")
        raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        (cwd / "result.json").write_bytes(raw)
        return SandboxResult(0, "", "", None, SandboxMode.SEATBELT, 0.0)


GOOD_MEAS = {
    "volume_mm3": 1000.0,
    "area_mm2": 600.0,
    "bbox_min": [0, 0, 0],
    "bbox_max": [10, 10, 10],
    "solids": 1,
    "mesh_watertight": True,
    "center_of_mass": [5, 5, 5],
}
GOOD_FEATURE = {
    "kind": "plane",
    "origin": [0, 0, 0],
    "axis": [0, 0, 1],
    "radius_mm": None,
    "depth_mm": None,
}


GOOD_MESH = {
    "triangles_in": 12,
    "triangles_out": 12,
    "degenerate_dropped": 0,
    "vertices_merged": 0,
    "vertices_unused_dropped": 0,
    "watertight": True,
    "winding_consistent": True,
    "volume_mm3": 1000.0,
    "bodies": 1,
    "expected_bodies": 1,
    "strict": True,
}


def _canned_build(tmp_path, analyze_payload):
    def result(job):
        if job["task"] == "clean_mesh":
            return {"ok": True, "mesh": GOOD_MESH}
        return {"ok": True} if job["task"] == "run_model" else analyze_payload

    sb = CannedSandbox(result)
    return Build123dBackend(sandbox=sb).build(BOX, tmp_path / "out")


def test_canned_good_result_is_accepted(tmp_path):
    r = _canned_build(tmp_path, {"ok": True, "measurements": GOOD_MEAS, "features": [GOOD_FEATURE]})
    assert r.ok, r.error
    assert r.measurements.volume_mm3 == 1000.0 and r.features[0].kind == "plane"


def _nested(depth: int) -> bytes:
    return b"[" * depth + b"]" * depth


BAD_PAYLOADS = {
    "huge": b'{"ok": true, "pad": "' + b"x" * (bb.MAX_RESULT_BYTES + 10) + b'"}',
    "garbage": b"\xff\xfe not json",
    "not-object": b"[1, 2, 3]",
    "nan": b'{"ok": true, "measurements": {"volume_mm3": NaN}, "features": []}',
    "infinity": b'{"ok": true, "measurements": {"volume_mm3": Infinity}, "features": []}',
    "deep-small": b'{"ok": true, "x": ' + _nested(100_000) + b"}",
    "deep-large": _nested(500_000),
    "extra-top-field": json.dumps(
        {"ok": True, "measurements": GOOD_MEAS, "features": [], "evil": 1}
    ).encode(),
    "extra-measurement-field": json.dumps(
        {"ok": True, "measurements": {**GOOD_MEAS, "evil": 1}, "features": []}
    ).encode(),
    "missing-measurement-field": json.dumps(
        {"ok": True, "measurements": {k: v for k, v in GOOD_MEAS.items() if k != "area_mm2"}}
    ).encode(),
    "string-number": json.dumps(
        {"ok": True, "measurements": {**GOOD_MEAS, "volume_mm3": "1000"}, "features": []}
    ).encode(),
    "bool-number": json.dumps(
        {"ok": True, "measurements": {**GOOD_MEAS, "volume_mm3": True}, "features": []}
    ).encode(),
    "negative-solids": json.dumps(
        {"ok": True, "measurements": {**GOOD_MEAS, "solids": -1}, "features": []}
    ).encode(),
    "bad-vector": json.dumps(
        {"ok": True, "measurements": {**GOOD_MEAS, "bbox_min": [0, 0]}, "features": []}
    ).encode(),
    "too-many-features": json.dumps(
        {"ok": True, "measurements": GOOD_MEAS, "features": [GOOD_FEATURE] * (bb.MAX_FEATURES + 1)}
    ).encode(),
    "extra-feature-field": json.dumps(
        {"ok": True, "measurements": GOOD_MEAS, "features": [{**GOOD_FEATURE, "evil": 1}]}
    ).encode(),
    "feature-nan-radius": b'{"ok": true, "measurements": '
    + json.dumps(GOOD_MEAS).encode()
    + b', "features": [{"kind": "x", "origin": [0,0,0], "axis": null, '
    b'"radius_mm": NaN, "depth_mm": null}]}',
    "ok-not-bool": b'{"ok": 1}',
    "error-not-string": b'{"ok": false, "error": {"a": 1}}',
}


@pytest.mark.parametrize("name", sorted(BAD_PAYLOADS))
def test_malformed_worker_result_fails_cleanly_in_build(tmp_path, name):
    sb = CannedSandbox(
        lambda job: {"ok": True} if job["task"] == "run_model" else BAD_PAYLOADS[name]
    )
    r = returns_within(lambda: Build123dBackend(sandbox=sb).build(BOX, tmp_path / "out"), 30)
    assert not r.ok and "invalid result" in r.error, r.error
    assert r.measurements is None


@pytest.mark.parametrize("name", ["huge", "nan", "deep-large", "extra-top-field", "bad-vector"])
def test_malformed_worker_result_fails_cleanly_in_queries(tmp_path, name):
    model = tmp_path / "m.step"
    model.write_bytes(b"ISO")
    sb = CannedSandbox(lambda job: BAD_PAYLOADS[name])
    backend = Build123dBackend(sandbox=sb)
    for call in (backend.measure, backend.features):
        with pytest.raises(BackendError, match="invalid result"):
            call(model)
    with pytest.raises(BackendError, match="invalid result"):
        backend.to_glb(model, tmp_path / "o.glb")
    with pytest.raises(BackendError, match="invalid result"):
        backend.render(model, tmp_path / "o.png", RenderRequest())


@no_fifo
def test_result_file_that_is_a_link_or_fifo_is_rejected(tmp_path):
    victim = tmp_path / "v.json"
    victim.write_text('{"ok": true}')
    link = tmp_path / "result.json"
    link.symlink_to(victim)
    res = returns_within(lambda: bb.load_worker_result(link, "run_model"))
    assert res is not None and not res["ok"]
    link.unlink()
    os.mkfifo(link)
    res = returns_within(lambda: bb.load_worker_result(link, "run_model"))
    assert res is not None and not res["ok"]
    assert bb.load_worker_result(tmp_path / "missing.json", "run_model") is None


def test_error_text_from_a_worker_is_bounded(tmp_path):
    sb = CannedSandbox(lambda job: {"ok": False, "error": "E" * 100_000, "line": 3})
    r = Build123dBackend(sandbox=sb).build(BOX, tmp_path / "out")
    assert not r.ok and len(r.error) <= bb.MAX_ERROR_CHARS and r.error_line == 3


def test_a_malformed_mesh_cleanup_report_fails_the_build(tmp_path):
    for bad in ({**GOOD_MESH, "extra": 1}, {**GOOD_MESH, "bodies": -1}, {**GOOD_MESH, "strict": 1}):

        def result(job, bad=bad):
            if job["task"] == "clean_mesh":
                return {"ok": True, "mesh": bad}
            return (
                {"ok": True}
                if job["task"] == "run_model"
                else {"ok": True, "measurements": GOOD_MEAS, "features": [GOOD_FEATURE]}
            )

        r = Build123dBackend(sandbox=CannedSandbox(result)).build(BOX, tmp_path / str(id(bad)))
        assert not r.ok and "mesh cleanup failed" in r.error
