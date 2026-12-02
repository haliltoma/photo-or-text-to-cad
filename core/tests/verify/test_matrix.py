"""Correct models pass every check; every corruption of the matrix fails the right check.

Models come from the real build123d backend (sandboxed workers), cached for the session and
built in parallel on first use.
"""

from __future__ import annotations

import pytest

from cadai_core.contracts import CheckStatus
from cadai_core.verify import verify_numeric

from .conftest import make_brief, retessellate
from .families import FAMILIES

CELLS = [(f, m) for f, fam in FAMILIES.items() for m in fam.mutations]


def _ids(gate, statuses=(CheckStatus.FAILED, CheckStatus.NOT_CHECKED)) -> set[str]:
    return {c.id for c in gate.checks if c.status in statuses}


@pytest.mark.parametrize("family", list(FAMILIES))
def test_correct_model_passes_all_checks(family, all_models):
    fam = FAMILIES[family]
    built = all_models.family(fam)
    brief = make_brief(fam, built)
    gate = verify_numeric(brief, built.result.measurements, built.result.features, built.stl)
    assert gate.passed, gate.summary + " " + str(_ids(gate))
    assert {c.status for c in gate.checks} == {CheckStatus.PASSED}
    assert gate.summary.endswith("tümü geçti.")


def test_sphere_part_passes_with_degenerate_triangle_policy(all_models, tmp_path):
    fam = FAMILIES["sphere_dome"]
    built = all_models.family(fam)
    # The backend now delivers a cleaned STL, so the case the policy exists for (a raw exporter
    # mesh with zero-area pole triangles that looks open) is made by re-exporting the STEP.
    raw = retessellate(built, "medium", tmp_path)
    gate = verify_numeric(
        make_brief(fam, built), built.result.measurements, built.result.features, raw
    )
    by_id = {c.id: c for c in gate.checks}
    assert gate.passed
    assert by_id["mesh.watertight"].status is CheckStatus.PASSED
    info = by_id["mesh.degenerate_faces"]
    assert info.status is CheckStatus.PASSED and info.required is False
    assert info.actual >= 1


@pytest.mark.parametrize(
    "family,mutation",
    [
        pytest.param(
            f,
            m,
            marks=pytest.mark.xfail(
                strict=True, reason=f"kör nokta: {FAMILIES[f].mutations[m].blind}"
            )
            if FAMILIES[f].mutations[m].blind
            else (),
            id=f"{f}-{m}",
        )
        for f, m in CELLS
    ],
)
def test_corrupted_model_fails_the_right_check(family, mutation, all_models):
    fam = FAMILIES[family]
    mut = fam.mutations[mutation]
    ref = all_models.family(fam)
    bad = all_models.family(fam, mutation)
    brief = make_brief(fam, ref)
    gate = verify_numeric(brief, bad.result.measurements, bad.result.features, bad.stl)
    assert not gate.passed
    failed = {c.id for c in gate.checks if c.status is CheckStatus.FAILED}
    assert any(i.startswith(p) for i in failed for p in mut.expect), (
        f"expected one of {mut.expect}, got {sorted(failed)}"
    )
