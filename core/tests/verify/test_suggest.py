"""suggest_expectations: a brief built from it passes its own model and fails a damaged one."""

from __future__ import annotations

import pytest

from cadai_core.brief import Expectations
from cadai_core.contracts import CheckStatus
from cadai_core.verify import suggest_expectations, verify_numeric

from .conftest import make_brief
from .families import FAMILIES


def _suggested_brief(fam, built):
    sug = suggest_expectations(built.result.measurements, built.result.features, built.stl)
    base = make_brief(fam, built, with_suggested=False)
    ex = Expectations.model_validate(sug)
    return base.model_copy(update={"expectations": ex}), sug


@pytest.mark.parametrize("family", list(FAMILIES))
def test_suggested_expectations_validate_and_pass_own_model(family, all_models):
    fam = FAMILIES[family]
    built = all_models.family(fam)
    brief, sug = _suggested_brief(fam, built)
    assert len(sug["holes"]) == len(fam.holes)
    assert sug["solid_points"] and sug["sections"]
    gate = verify_numeric(brief, built.result.measurements, built.result.features, built.stl)
    assert all(c.status is CheckStatus.PASSED for c in gate.checks), gate.summary
    # the same draft works without B-rep features too (holes measured on the mesh)
    gate2 = verify_numeric(brief, built.result.measurements, [], built.stl)
    assert not [c.id for c in gate2.checks if c.status is CheckStatus.FAILED]


@pytest.mark.parametrize(
    "family,mutation",
    [
        ("plate", "hole_shifted_0.5"),
        ("shell_box", "wall_1.6_not_1.2"),
        ("blind_holes", "blind_depth_14_not_12"),
        ("filleted", "fillet_r2_not_r1"),
        ("pocket_block", "pocket_1mm_too_deep"),
    ],
)
def test_suggested_brief_fails_a_damaged_model(family, mutation, all_models):
    fam = FAMILIES[family]
    brief, _ = _suggested_brief(fam, all_models.family(fam))
    bad = all_models.family(fam, mutation)
    gate = verify_numeric(brief, bad.result.measurements, bad.result.features, bad.stl)
    assert not gate.passed


def test_suggested_hole_orientation_matches_how_it_is_drilled(all_models):
    fam = FAMILIES["blind_holes"]
    built = all_models.family(fam)
    sug = suggest_expectations(built.result.measurements, built.result.features, built.stl)
    top = next(h for h in sug["holes"] if abs(h["position"][2] - 20) < 0.01)
    assert top["through"] is False and top["axis"][2] < -0.99
    assert abs(top["depth"]["value"] - 12.0) < 0.01
