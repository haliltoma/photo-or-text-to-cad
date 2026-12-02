"""2.8-F3: the false alarms of the line evaluation, on the GENUINE briefs and model sources the
AI wrote then (``tests/fixtures/real_parts``): the oblique holes of part 23, the stepped bore
of part 11 (three spellings), the tube bore of part 28."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cadai_core.brief import DesignBrief
from cadai_core.contracts import CheckStatus
from cadai_core.verify import verify_numeric

from .conftest import status_map

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "real_parts"


def brief_of(part: str, name: str = "brief.json", **patch) -> DesignBrief:
    data = json.loads((FIXTURES / part / name).read_text("utf-8"))
    for k, v in patch.items():
        data["expectations"][k] = v
    return DesignBrief.model_validate(data)


def gate_of(models, part: str, brief: DesignBrief):
    built = models.build(f"real{part}", (FIXTURES / part / "model.py").read_text("utf-8"))
    return verify_numeric(brief, built.result.measurements, built.result.features, built.stl)


def holes_failing(gate) -> list[str]:
    return [
        c.id
        for c in gate.checks
        if c.id.startswith("hole.") and c.status is not CheckStatus.PASSED and c.required
    ]


def test_23_oblique_holes_pass_at_the_default_tolerance(models) -> None:
    brief = brief_of("23")
    assert {h.position_tol for h in brief.expectations.holes} == {0.2}
    gate = gate_of(models, "23", brief)
    assert holes_failing(gate) == [], [c.message for c in gate.blocking]
    st = status_map(gate)
    for h in ("h1", "h2", "h3", "h4"):
        assert st[f"hole.{h}.position"] == "passed"
    assert gate.passed, [c.id for c in gate.blocking]


def test_23_a_really_shifted_oblique_hole_still_fails(models) -> None:
    data = json.loads((FIXTURES / "23" / "brief.json").read_text("utf-8"))
    data["expectations"]["holes"][1]["position"][0] += 1.0  # h2: 1 mm off along X
    gate = gate_of(models, "23", DesignBrief.model_validate(data))
    assert status_map(gate)["hole.h2.position"] == "failed"
    assert status_map(gate)["hole.h3.position"] == "passed"


@pytest.mark.parametrize("name", ["brief.json", "brief_blind.json", "brief_compound.json"])
def test_11_every_spelling_of_the_stepped_bore_passes(models, name) -> None:
    """Defect 5: separate holes (through + blind), the blind spelling of the narrow bore, and
    one compound hole (through, counterbore mouth) are all right for the right model."""
    gate = gate_of(models, "11", brief_of("11", name))
    assert holes_failing(gate) == [], [(c.id, c.message) for c in gate.blocking]
    assert gate.passed, [(c.id, c.message) for c in gate.blocking]


def test_11_a_wrong_blind_depth_still_fails(models) -> None:
    data = json.loads((FIXTURES / "11" / "brief_blind.json").read_text("utf-8"))
    data["expectations"]["holes"][0]["depth"]["value"] = 20.0  # the socket is at 26
    gate = gate_of(models, "11", DesignBrief.model_validate(data))
    assert status_map(gate)["hole.h1.depth"] == "failed"


def test_28_an_unlisted_tube_bore_blocks_with_a_message_that_names_it(models) -> None:
    """Defect 6: the main bore found as an extra hole says where it is, how wide, along which
    axis, and that it may be the part's own bore to add to holes[]."""
    gate = gate_of(models, "28", brief_of("28", "brief_exhaustive.json"))
    extra = next(c for c in gate.checks if c.id == "holes.extra")
    assert extra.status is CheckStatus.FAILED and extra.required
    msg = extra.message or ""
    assert "Ø28" in msg and "(0,00; 0,00; 40,00)" in msg
    assert "eksen (0,00; 0,00; −1,00)" in msg
    assert "ana iç boşluğu" in msg and "holes[]" in msg
    assert "holes[]" in (extra.fix_hint or "")


def test_28_with_the_bore_listed_the_extra_check_passes(models) -> None:
    gate = gate_of(models, "28", brief_of("28", "brief_with_bore.json"))
    assert status_map(gate)["holes.extra"] == "passed"
    assert holes_failing(gate) == [], [(c.id, c.message) for c in gate.blocking]


def test_28_radial_holes_in_a_curved_face_are_not_failed_for_a_missing_entry(models) -> None:
    """Defect 4, last paragraph: no entry face to find means the position along the axis is not
    measurable: not a failure; a lateral shift is still one."""
    data = json.loads((FIXTURES / "28" / "brief.json").read_text("utf-8"))
    r1 = data["expectations"]["holes"][0]  # radial along -X at (18, 0, 37)
    r1["position"] = [12.0, 0.0, 37.0]  # 6 mm along the axis from the declared mouth
    gate = gate_of(models, "28", DesignBrief.model_validate(data))
    pos = next(c for c in gate.checks if c.id == f"hole.{r1['id']}.position")
    assert pos.status is CheckStatus.NOT_CHECKED and pos.required is False
    assert "giriş yüzü" in (pos.message or "")
    # the axis, the diameter and the void points still hold the hole
    assert status_map(gate)[f"hole.{r1['id']}.diameter"] == "passed"
    assert status_map(gate)[f"hole.{r1['id']}.axis"] == "passed"
    r1["position"] = [18.0, 2.0, 37.0]  # 2 mm sideways: really wrong
    gate = gate_of(models, "28", DesignBrief.model_validate(data))
    assert status_map(gate)[f"hole.{r1['id']}.position"] == "failed"
