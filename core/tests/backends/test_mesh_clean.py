"""The delivered STL/GLB are cleaned in the sandbox and tested strictly (task 2.8-F2, item 1)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
import trimesh

from cadai_core.backends.build123d_backend import Build123dBackend

from . import sources_f2 as F

BENCH = Path(__file__).resolve().parents[3] / "bench"


@pytest.fixture(scope="module")
def sleeve(tmp_path_factory):
    out = tmp_path_factory.mktemp("sleeve")
    result = Build123dBackend().build(F.DIMPLED_SLEEVE, out / "b")
    assert result.ok, result.error
    return result


def test_the_delivered_stl_has_no_zero_area_triangles_and_is_watertight(sleeve) -> None:
    # an STL is a triangle soup: the reader's own merge must find a closed, consistent shell
    mesh = trimesh.load(sleeve.files["stl"], process=True, force="mesh")
    assert int((mesh.area_faces <= 1e-12).sum()) == 0
    assert mesh.is_watertight and mesh.is_winding_consistent and mesh.volume > 0
    assert len(mesh.split(only_watertight=False)) == sleeve.measurements.solids
    assert sleeve.measurements.mesh_watertight is True


def test_the_cleanup_is_reported_in_the_files(sleeve) -> None:
    report = json.loads(Path(sleeve.files["mesh_report"]).read_text())
    assert report["degenerate_dropped"] >= 30
    assert report["watertight"] is True and report["bodies"] == sleeve.measurements.solids


def test_the_glb_is_cleaned_too(sleeve) -> None:
    mesh = trimesh.load(sleeve.files["glb"], force="mesh", process=False)
    assert int((mesh.area_faces <= 1e-12).sum()) == 0


def test_the_bench_referee_accepts_the_delivered_stl_watertightness(sleeve) -> None:
    proc = subprocess.run(
        [sys.executable, "-I", "-c", "print(1)"], capture_output=True, text=True, check=True
    )
    assert proc.stdout.strip() == "1"
    uv = subprocess.run(
        ["uv", "run", str(BENCH / "validate.py"), "28-dimpled-sleeve", sleeve.files["stl"]],
        capture_output=True,
        text=True,
        check=False,
    )
    verdict = json.loads(uv.stdout.strip().splitlines()[-1])
    assert verdict["checks"]["watertight"] == "pass", verdict


def test_the_fluted_knob_is_delivered_closed(tmp_path) -> None:
    result = Build123dBackend().build(F.FLUTED_KNOB, tmp_path / "b")
    assert result.ok, result.error
    mesh = trimesh.load(result.files["stl"], process=True, force="mesh")
    assert mesh.is_watertight and mesh.is_winding_consistent and mesh.volume > 0
    assert result.measurements.mesh_watertight is True


def test_clean_triangles_drops_slivers_and_merges_vertices() -> None:
    from cadai_core.backends._w_clean import clean_triangles

    quad = [
        [[0, 0, 0], [1, 0, 0], [0, 1, 0]],
        [[1, 0, 0], [1, 1, 0], [0, 1, 0]],
        [[0.5, 0.5, 0], [0.5, 0.5, 0], [0.7, 0.2, 0]],  # zero area
    ]
    vertices, faces, counts = clean_triangles(quad)
    assert len(faces) == 2 and len(vertices) == 4
    assert counts["degenerate_dropped"] == 1 and counts["vertices_merged"] == 2
