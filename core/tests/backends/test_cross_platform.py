"""The same model must come out the same on macOS, Linux and Windows.

Numbers are analytic (so every platform is compared with the mathematics, and therefore with
each other); pictures are compared structurally, never pixel by pixel. The render must not need
a display: the worker runs with a scrubbed environment and a numpy rasteriser.
"""

from __future__ import annotations

import io
import math
import sys

import pytest
from PIL import Image

from cadai_core.backends.api import RenderRequest, View
from cadai_core.backends.build123d_backend import Build123dBackend

PART = """
from build123d import *
PARAMS = {"w": 40.0, "d": 30.0, "h": 20.0, "hole_d": 6.0}
result = Box(PARAMS["w"], PARAMS["d"], PARAMS["h"], align=(Align.MIN, Align.MIN, Align.MIN))
result -= Pos(20, 15, 0) * Cylinder(PARAMS["hole_d"] / 2, PARAMS["h"] * 2)
"""
VOLUME = 40 * 30 * 20 - math.pi * 3.0**2 * 20
AREA = 2 * (40 * 30 + 40 * 20 + 30 * 20) - 2 * math.pi * 3.0**2 + 2 * math.pi * 3.0 * 20


@pytest.fixture(scope="module")
def built(backend, tmp_path_factory):
    out = tmp_path_factory.mktemp("xplat") / "out"
    r = backend.build(PART, out)
    assert r.ok, r.error
    return r


def test_measurements_equal_the_mathematics(built):
    m = built.measurements
    assert m.volume_mm3 == pytest.approx(VOLUME, rel=1e-6)
    assert m.area_mm2 == pytest.approx(AREA, rel=1e-6)
    assert m.bbox_min == pytest.approx((0, 0, 0), abs=1e-6)
    assert m.bbox_max == pytest.approx((40, 30, 20), abs=1e-6)
    assert m.solids == 1 and m.mesh_watertight is True


def test_exports_are_valid_files_with_the_same_content(built):
    import trimesh

    files = {k: v for k, v in built.files.items()}
    assert {"step", "stl", "glb"} <= set(files)
    with open(files["step"], "rb") as f:
        head = f.read(200)
    assert head.startswith(b"ISO-10303-21")
    stl = trimesh.load(files["stl"], force="mesh")
    assert stl.is_watertight and stl.volume == pytest.approx(VOLUME, rel=2e-3)
    assert stl.bounds.ravel().tolist() == pytest.approx([0, 0, 0, 40, 30, 20], abs=1e-4)
    glb = trimesh.load(files["glb"], force="mesh")
    assert glb.bounds.ravel().tolist() == pytest.approx([0, 0, 0, 40, 30, 20], abs=1e-3)
    assert glb.volume == pytest.approx(VOLUME, rel=2e-3)


def test_model_source_with_a_unicode_comment_and_crlf_line_ends_builds(backend, tmp_path):
    src = "# Türkçe açıklama: ğüşiöç İ\r\nfrom build123d import *\r\nresult = Box(10, 10, 10)\r\n"
    r = backend.build(src, tmp_path / "o")
    assert r.ok, r.error
    assert r.measurements.volume_mm3 == pytest.approx(1000.0)
    assert "Türkçe" in (tmp_path / "o" / "model.py").read_text(encoding="utf-8")


def test_a_path_with_spaces_and_non_ascii_letters_works(backend, tmp_path):
    out = tmp_path / "çıktı klasörü ğ" / "model out"
    r = backend.build("from build123d import *\nresult = Box(5, 5, 5)\n", out)
    assert r.ok, r.error
    assert r.measurements.volume_mm3 == pytest.approx(125.0)
    sheet = backend.render(
        out / "model.step", tmp_path / "çıktı klasörü ğ" / "r.png", RenderRequest(views=(View.ISO,))
    )
    assert sheet.is_file()


def test_the_contact_sheet_is_a_real_picture_without_a_display(built, backend, tmp_path):
    """Structure, not pixels: size limit, several colours, the part fills a sensible share."""
    png = backend.render(
        built.files["step"], tmp_path / "sheet.png", RenderRequest(max_side_px=800)
    )
    img = Image.open(io.BytesIO(png.read_bytes())).convert("RGB")
    w, h = img.size
    assert 256 <= max(w, h) <= 800
    colours = img.getcolors(maxcolors=1 << 20) or []
    assert len(colours) > 20  # shaded, not flat
    background = max(colours)[1]
    painted = sum(n for n, c in colours if c != background) / (w * h)
    assert 0.05 < painted < 0.9
    # the painted pixels are not all in one corner: every quadrant has some
    px = img.load()
    quadrants = {
        (x * 2 // w, y * 2 // h)
        for x in range(0, w, 7)
        for y in range(0, h, 7)
        if px[x, y] != background
    }
    assert len(quadrants) == 4


def test_the_worker_environment_has_no_display_variables(backend, tmp_path):
    from cadai_core.backends.sandbox import default_sandbox

    sb = default_sandbox(require_strong=False)
    script = tmp_path / "s"
    script.mkdir()
    (script / "s.py").write_text(
        "import os\nprint(sorted(k for k in os.environ if 'DISPLAY' in k or 'WAYLAND' in k))\n"
    )
    from cadai_core.backends.sandbox import SandboxLimits

    r = sb.run(
        [sys.executable, "-I", "s.py"],
        cwd=script,
        limits=SandboxLimits(timeout_s=30, max_children=2),
    )
    assert r.ok, r.stderr
    assert r.stdout.strip() == "[]"


def test_a_default_backend_exists_for_this_platform():
    assert isinstance(Build123dBackend(sandbox_policy="allow_limited"), Build123dBackend)
