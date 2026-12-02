"""Failure paths of build(): it never raises for script problems, it reports them."""

from __future__ import annotations

import time

import psutil
import pytest

from cadai_core.backends.build123d_backend import Build123dBackend

HEAD = "from build123d import *\n"


def _fail(backend, out, source, **kw):
    r = backend.build(source, out, **kw)
    assert not r.ok
    assert r.measurements is None
    assert r.error
    assert len(r.error) <= 620
    return r


def test_syntax_error_reports_line(backend, out):
    r = _fail(backend, out, HEAD + "x = 1\nresult = Box(1, 2\n")
    assert "SyntaxError" in r.error
    assert r.error_line in (3, 4)  # the parser may blame the unclosed call or the next line


def test_runtime_error_reports_exact_line(backend, out):
    src = HEAD + "a = 2\nb = Box(10, 10, 10)\nc = a / (a - 2)\nresult = b\n"
    r = _fail(backend, out, src)
    assert "ZeroDivisionError" in r.error
    assert r.error_line == 4
    assert "c = a / (a - 2)" in r.error


def test_error_inside_helper_function_points_at_script_line(backend, out):
    src = HEAD + "def make(n):\n    return Box(n, n, n).no_such_method()\n\nresult = make(3)\n"
    r = _fail(backend, out, src)
    assert "AttributeError" in r.error
    assert r.error_line == 3  # the line inside model.py where it blew up, not build123d's


def test_kernel_error_is_trimmed(backend, out):
    src = HEAD + "result = Box(1, 1, 1)\nresult = fillet(result.edges(), 50)\n"
    r = _fail(backend, out, src)
    assert r.error_line == 3
    assert len(r.error) <= 620


def test_missing_result(backend, out):
    r = _fail(backend, out, HEAD + "p = Box(1, 1, 1)\n")
    assert "result" in r.error and r.error_line is None


@pytest.mark.parametrize(
    "expr", ["5", "'a box'", "Rectangle(10, 10)", "Box(1, 1, 1).faces()", "None"]
)
def test_result_must_be_a_solid(backend, out, expr):
    r = _fail(backend, out, HEAD + f"result = {expr}\n")
    assert "Part, Solid or Compound" in r.error


def test_empty_solid_is_rejected(backend, out):
    r = _fail(backend, out, HEAD + "b = Box(5, 5, 5)\nresult = b - b\n")
    assert "empty" in r.error or "Part, Solid" in r.error


def test_script_calling_exit_is_an_error(backend, out):
    r = _fail(backend, out, HEAD + "import sys\nsys.exit(3)\n")
    assert "exit" in r.error


def test_script_that_kills_its_own_process_is_reported(backend, out):
    r = _fail(backend, out, "import os\nos._exit(7)\n")
    assert "7" in r.error and "without a result" in r.error


def test_infinite_loop_is_killed_by_timeout_and_gone(backend, out):
    before = {p.pid for p in psutil.Process().children(recursive=True)}
    t0 = time.monotonic()
    r = _fail(backend, out, "while True:\n    pass\n", timeout_s=3)
    assert time.monotonic() - t0 < 15
    assert "timed out" in r.error
    time.sleep(0.2)
    after = {p.pid for p in psutil.Process().children(recursive=True)}
    assert after <= before, f"leftover processes: {after - before}"


def test_memory_hog_is_killed(out):
    backend = Build123dBackend(memory_mb=700)
    src = "chunks = []\nwhile True:\n    chunks.append(b'x' * 50_000_000)\n"
    before = {p.pid for p in psutil.Process().children(recursive=True)}
    r = _fail(backend, out, src, timeout_s=60)
    assert "memory" in r.error
    time.sleep(0.2)
    assert {p.pid for p in psutil.Process().children(recursive=True)} <= before


def test_huge_stdout_is_bounded_and_does_not_break_the_build(backend, out):
    src = HEAD + "print('x' * 20_000_000)\nresult = Box(2, 2, 2)\n"
    r = backend.build(src, out)
    assert r.ok, r.error
    assert len(r.stdout_tail) <= 4100


def test_stdout_of_the_script_is_returned(backend, out):
    r = backend.build(HEAD + "print('hello from the model')\nresult = Box(2, 2, 2)\n", out)
    assert r.ok and "hello from the model" in r.stdout_tail


def test_sandbox_mode_is_reported_in_the_result(backend, out):
    r = backend.build(HEAD + "result = Box(2, 2, 2)\n", out)
    assert r.stdout_tail.startswith(f"[sandbox={backend.sandbox.mode.value}]")


def test_build_part_and_multi_solid_results(backend, out):
    src = HEAD + (
        "with BuildPart() as bp:\n    Box(2, 2, 2)\n"
        "    with Locations((10, 0, 0)):\n        Box(2, 2, 2)\n"
        "result = bp\n"
    )
    r = backend.build(src, out)
    assert r.ok, r.error
    assert r.measurements.solids == 2
    assert r.measurements.volume_mm3 == pytest.approx(16.0)


def test_failed_build_leaves_no_stale_step(backend, out):
    ok = backend.build(HEAD + "result = Box(2, 2, 2)\n", out)
    assert ok.ok
    bad = backend.build(HEAD + "result = 5\n", out)
    assert not bad.ok and "step" not in bad.files
    assert not (out / "model.step").exists()


# --------------------------------------------------------------------------- invalid B-rep (2.8-F2)

BOWTIE = """
from build123d import *
PARAMS = {"w": 10.0}
pts = [(0, 0), (PARAMS["w"], 14), (PARAMS["w"], 0), (0, 8)]
face = Face(Wire.make_polygon([Vector(x, y, 0) for x, y in pts], close=True))
result = Solid.extrude(face, Vector(0, 0, 5))
"""


def test_an_invalid_solid_is_explained_with_where_and_what_to_do(backend, tmp_path) -> None:
    result = backend.build(BOWTIE, tmp_path / "o")
    assert not result.ok
    text = result.error or ""
    assert "not a valid B-rep solid" in text
    assert "crosses itself" in text and "near (" in text  # what is wrong, roughly where
    assert "fillet" in text and ".is_valid" in text  # a concrete tip for the author
