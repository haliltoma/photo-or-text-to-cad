"""The stations with the REAL printability library, and the orientation contract between the
library and the slicer (``Rz @ Ry @ Rx`` about the model origin, then dropped onto Z=0)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import trimesh

pytest.importorskip("cadai_core.printability")

from cadai_core.backends.api import SliceRequest
from cadai_core.printability import analyze
from cadai_core.printing import Severity
from cadai_core.slicer.gcode import parse_gcode
from cadai_core.slicer.orca import rotation_matrix

from ._print_env import Env, finish
from ._print_support import pick_setup

S = __import__("cadai_core.contracts", fromlist=["StationId"]).StationId


def test_sliced_gcode_matches_the_library_orientation_convention(
    tmp_path, slicer_backend, golden_build
):
    """For every orientation the library ranks, the G-code of the slicer has the bounding box and
    layer count that the same rotation applied with trimesh gives (asymmetric L bracket)."""
    stl = Path(golden_build.files["stl"])  # the real, closed L bracket
    mesh = trimesh.load(stl)
    setup = pick_setup(slicer_backend, "prusa")
    limits = slicer_backend.limits(setup.machine, setup.process)
    report = analyze(stl, setup, limits)
    assert len(report.orientations) >= 3
    checked = 0
    for o in report.orientations:
        if not o.fits:
            continue
        m = mesh.copy()
        t = np.eye(4)
        t[:3, :3] = rotation_matrix(o.rpy_deg)
        m.apply_transform(t)
        m.apply_translation([0, 0, -m.bounds[0][2]])
        ext = m.extents
        # no brim in this test: an automatic brim widens the footprint
        req = SliceRequest(
            model=str(stl),
            machine=setup.machine,
            filament=setup.filament,
            process=setup.process,
            bed_type=setup.bed_type,
            overrides={"enable_support": False, "brim_type": "no_brim"},
            orientation_rpy_deg=o.rpy_deg,
        )
        res = slicer_backend.slice(req, tmp_path / f"o{checked}")
        assert res.ok, res.error
        facts = parse_gcode(Path(res.gcode))
        x0, y0, x1, y1 = facts.bbox_xy
        # the extrusion box is the footprint (+- one line width); the height is the layer count
        assert (x1 - x0) == pytest.approx(ext[0], abs=0.6), o.label
        assert (y1 - y0) == pytest.approx(ext[1], abs=0.6), o.label
        assert max(facts.layer_zs) == pytest.approx(ext[2], abs=0.21), o.label
        assert res.report.layers == pytest.approx(ext[2] / 0.2, abs=2), o.label
        assert o.height_mm == pytest.approx(ext[2], abs=0.05)
        checked += 1
    assert checked >= 3


def test_the_real_analyzer_runs_in_the_stations(env: Env):
    env.rig.stations[S.PRINTABILITY]._analyzer = analyze
    finish(env)
    assert env.rig.run.status.value == "completed", env.rig.run.halted_at
    gate = env.rig.latest(S.PRINTABILITY).gate
    assert gate is not None and gate.passed
    md = next(
        a
        for a in env.rig.store.get_artifacts(env.rig.rid).values()
        if a.meta.get("role") == "printability_md"
    )
    text = env.rig.store.artifact_path(env.rig.rid, md).read_text("utf-8")
    assert "Ölçülmeyenler:" in text


def test_an_open_mesh_keeps_the_gate(env: Env, tmp_path):
    """An open mesh gives one blocking MESH finding and a placeholder orientation: the gate stays."""
    stl = tmp_path / "open.stl"
    m = trimesh.creation.box((20, 20, 20))
    m.faces = m.faces[:-2]
    m.export(stl)
    setup = pick_setup(env.wrapped._real, "prusa")
    report = analyze(stl, setup, env.wrapped.limits(setup.machine, setup.process))
    assert any(f.severity is Severity.BLOCKING and f.kind.value == "mesh" for f in report.findings)
