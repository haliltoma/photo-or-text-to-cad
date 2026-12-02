"""Mesh-only models (no B-rep features): holes are measured on cross sections.

Cells the mesh path cannot catch are listed in MESH_BLIND and run as strict xfail, so the
report names them and an improvement turns them into a failure to update the list.
"""

from __future__ import annotations

import pytest

from cadai_core.contracts import CheckStatus
from cadai_core.verify import verify_numeric

from .conftest import make_brief
from .families import FAMILIES

HOLE_CELLS = [
    (f, m)
    for f, fam in FAMILIES.items()
    for m in fam.mutations
    if m in ("hole_shifted_0.5", "hole_d_plus_0.4", "extra_hole", "hole_missing")
    or m.startswith(("blind_depth", "bore_d"))
]

#: corruptions only a B-rep feature list can see
MESH_BLIND: dict[tuple[str, str], str] = {
    (
        "l_bracket",
        "extra_hole",
    ): "fazladan delik ince bir bölgede; kesit/nokta/hacim yakalamıyor, mesh yolunda delik sayılamaz",
    ("blind_holes", "extra_hole"): "fazladan kör delik küçük (hacim %0,1); kesit/nokta ağında yok",
}


@pytest.mark.parametrize("family", list(FAMILIES))
def test_correct_mesh_only_model_has_no_failed_check(family, all_models):
    fam = FAMILIES[family]
    built = all_models.family(fam)
    gate = verify_numeric(make_brief(fam, built), built.result.measurements, [], built.stl)
    assert not [c.id for c in gate.checks if c.status is CheckStatus.FAILED]
    # whatever is not measured is named, and only the non-required "extra holes" may stay open
    open_ids = [c.id for c in gate.blocking]
    assert open_ids == [] or all(i.endswith(".axis") for i in open_ids), open_ids


@pytest.mark.parametrize(
    "family,mutation",
    [
        pytest.param(
            f,
            m,
            marks=pytest.mark.xfail(
                strict=True, reason=f"kör nokta (mesh yolu): {MESH_BLIND[f, m]}"
            )
            if (f, m) in MESH_BLIND
            else (),
            id=f"{f}-{m}",
        )
        for f, m in HOLE_CELLS
    ],
)
def test_corrupted_mesh_only_model_blocks_the_gate(family, mutation, all_models):
    fam = FAMILIES[family]
    ref = all_models.family(fam)
    bad = all_models.family(fam, mutation)
    gate = verify_numeric(make_brief(fam, ref), bad.result.measurements, [], bad.stl)
    assert not gate.passed
    blocked = {c.id for c in gate.blocking}
    expect = fam.mutations[mutation].expect
    if mutation == "extra_hole":  # a mesh cannot count holes: only the knock-on effects show
        expect = ("section.", "solid.", "void.", "volume")
    assert any(i.startswith(p) for i in blocked for p in expect), sorted(blocked)
