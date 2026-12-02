"""'Not checked' is never 'passed': what cannot be measured blocks the gate."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import trimesh
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from cadai_core.brief import Dim, Hole, Source
from cadai_core.contracts import CheckStatus
from cadai_core.verify import verify_numeric

from .conftest import make_brief, status_map
from .families import FAMILIES


def _hole(id_, pos, d=4.0, axis=(0.0, 0.0, -1.0)) -> Hole:
    return Hole(
        id=id_, diameter=Dim(value=d, source=Source.USER), position=pos, axis=axis, through=True
    )


def _with_holes(brief, holes):
    ex = brief.expectations.model_copy(update={"holes": tuple(holes)})
    return brief.model_copy(update={"expectations": ex})


def test_unmeasurable_hole_without_features_blocks_the_gate(models):
    fam = FAMILIES["plate"]
    built = models.family(fam)
    # a hole the model does not have, and no B-rep features to say so
    brief = _with_holes(make_brief(fam, built), [_hole("9", (30.0, 20.0, 5.0))])
    gate = verify_numeric(brief, built.result.measurements, [], built.stl)
    s = status_map(gate)
    assert not gate.passed
    for key in ("diameter", "position", "axis"):
        assert s[f"hole.9.{key}"] == "not_checked"
    blocking = {c.id for c in gate.blocking}
    assert "hole.9.position" in blocking
    assert next(c for c in gate.checks if c.id == "hole.9.position").required is True


def test_hole_missing_with_features_present_is_failed_not_unchecked(models):
    fam = FAMILIES["plate"]
    built = models.family(fam)
    brief = _with_holes(make_brief(fam, built), [_hole("9", (30.0, 20.0, 5.0))])
    gate = verify_numeric(brief, built.result.measurements, built.result.features, built.stl)
    c = next(c for c in gate.checks if c.id == "hole.9.position")
    assert c.status is CheckStatus.FAILED
    assert "en yakın delik" in c.message


def test_mesh_path_measures_holes_of_a_correct_model(models):
    fam = FAMILIES["plate"]
    built = models.family(fam)
    gate = verify_numeric(make_brief(fam, built), built.result.measurements, [], built.stl)
    s = status_map(gate)
    assert all(
        s[f"hole.{i}.{k}"] == "passed" for i in "123" for k in ("diameter", "position", "axis")
    )
    assert s["holes.extra"] == "not_checked"  # honest: a mesh cannot say which holes are extra
    assert gate.passed  # holes.extra is not required


def _open_copy(stl: Path, out: Path) -> Path:
    mesh = trimesh.load(str(stl), force="mesh", process=True)
    keep = np.ones(len(mesh.faces), bool)
    keep[int(np.flatnonzero(mesh.face_normals[:, 2] > 0.99)[0])] = False
    mesh.update_faces(keep)
    mesh.export(out)
    return out


@pytest.fixture(scope="module")
def plate(models, tmp_path_factory):
    fam = FAMILIES["plate"]
    built = models.family(fam)
    return {
        "fam": fam,
        "built": built,
        "brief": make_brief(fam, built),
        "open": _open_copy(built.stl, tmp_path_factory.mktemp("open") / "open.stl"),
        "missing": tmp_path_factory.mktemp("none") / "nothing.stl",
    }


REAL_HOLES = ((10, 10), (50, 10), (15, 30))
MESH_NEEDING = ("volume", "solid.", "void.", "points.", "section.", "wall.", "min_wall")


@settings(
    max_examples=40,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(
    scenario=st.sampled_from(["no_features", "open_mesh", "bad_path", "some_features"]),
    holes=st.lists(
        st.tuples(
            st.floats(2, 58),
            st.floats(2, 38),
            st.floats(2, 7),
        ),
        max_size=4,
    ),
    keep=st.lists(st.booleans(), min_size=8, max_size=8),
)
def test_unmeasured_checks_are_never_passed(plate, scenario, holes, keep):
    built, brief = plate["built"], plate["brief"]
    brief = _with_holes(
        brief,
        [_hole(str(i + 1), (x, y, 5.0), d) for i, (x, y, d) in enumerate(holes)],
    )
    feats = list(built.result.features)
    stl = built.stl
    if scenario == "no_features":
        feats = []
    elif scenario == "open_mesh":
        stl = plate["open"]
    elif scenario == "bad_path":
        stl = plate["missing"]
    else:  # a random subset of the features is all the gate is given
        feats = [f for f, k in zip(feats, keep, strict=False) if k]
    gate = verify_numeric(brief, built.result.measurements, feats, stl)
    for c in gate.checks:
        if c.status is CheckStatus.PASSED:
            # a passed check always carries what was measured against what was expected
            assert c.actual is not None or c.id in ("mesh.degenerate_faces",), c.id
        else:
            assert c.message and c.fix_hint, c.id
    if scenario in ("open_mesh", "bad_path"):
        passed = [c.id for c in gate.checks if c.status is CheckStatus.PASSED]
        assert "mesh.watertight" not in passed
        assert not [i for i in passed if i.startswith(MESH_NEEDING)]
        assert not gate.passed
    st_ = status_map(gate)
    if scenario in ("no_features", "some_features"):
        # a hole at a random place is not a hole of the part: its position must not pass
        # unless the random place really sits on one of the part's holes
        for i, (x, y, _d) in enumerate(holes):
            if not any(abs(x - hx) < 1.0 and abs(y - hy) < 1.0 for hx, hy in REAL_HOLES):
                assert st_[f"hole.{i + 1}.position"] != "passed", (x, y)
