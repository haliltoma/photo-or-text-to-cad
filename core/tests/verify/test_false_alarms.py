"""A correct model must not fail: any STL fineness, within-tolerance deviations, sphere poles.
A really open mesh must fail."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import trimesh

from cadai_core.contracts import CheckStatus
from cadai_core.verify import verify_numeric

from .conftest import TESS, make_brief, retessellate, status_map
from .families import FAMILIES


@pytest.mark.parametrize("level", list(TESS))
@pytest.mark.parametrize("family", list(FAMILIES))
def test_correct_model_passes_at_every_stl_fineness(family, level, all_models, tmp_path_factory):
    fam = FAMILIES[family]
    built = all_models.family(fam)
    brief = make_brief(fam, built)  # points and sections come from the medium default mesh
    stl = retessellate(built, level, tmp_path_factory.mktemp("tess"))
    gate = verify_numeric(brief, built.result.measurements, built.result.features, stl)
    assert gate.passed, f"{level}: {gate.summary} {[c.id for c in gate.blocking]}"
    assert all(c.status is CheckStatus.PASSED for c in gate.checks)


def test_deviations_inside_tolerance_pass(models):
    fam = FAMILIES["plate"]
    brief = make_brief(fam, models.family(fam))
    # 0.1 mm hole shift and 0.1 mm bigger diameter are inside 0.2 mm tolerances
    near = models.build("plate/near", fam.source, {"h1_dx": 0.1, "d1": 6.1})
    gate = verify_numeric(brief, near.result.measurements, near.result.features, near.stl)
    st = status_map(gate)
    assert st["hole.1.position"] == "passed" and st["hole.1.diameter"] == "passed"


def test_really_open_mesh_fails_and_dependents_are_not_checked(models, tmp_path):
    fam = FAMILIES["plate"]
    built = models.family(fam)
    brief = make_brief(fam, built)
    mesh = trimesh.load(str(built.stl), force="mesh", process=True)
    top = mesh.face_normals[:, 2] > 0.99
    drop = int(np.flatnonzero(top)[0])
    keep = [i != drop for i in range(len(mesh.faces))]
    mesh.update_faces(keep)
    open_stl = Path(tmp_path) / "open.stl"
    mesh.export(open_stl)
    gate = verify_numeric(brief, built.result.measurements, built.result.features, open_stl)
    st = status_map(gate)
    assert not gate.passed
    assert st["mesh.watertight"] == "failed"
    assert st["volume"] == "not_checked"
    assert st["points.solid"] == "not_checked" and st["points.void"] == "not_checked"
    assert all(v == "not_checked" for k, v in st.items() if k.startswith("section."))
    # size and B-rep hole checks need no closed mesh and still run
    assert st["size.x"] == "passed" and st["hole.1.diameter"] == "passed"


def test_unreadable_mesh_is_a_failed_gate(models, tmp_path):
    fam = FAMILIES["plate"]
    built = models.family(fam)
    gate = verify_numeric(
        make_brief(fam, built),
        built.result.measurements,
        built.result.features,
        tmp_path / "missing.stl",
    )
    st = status_map(gate)
    assert not gate.passed and st["mesh.watertight"] == "failed"
    assert st["volume"] == "not_checked"
