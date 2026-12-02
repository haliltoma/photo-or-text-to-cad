"""Regression for the line evaluation (parts 04, 06, 21, 22, 24, 25).

Each part is built with the real build123d kernel. A correctly written brief must not raise a
false alarm (holes with countersink, counterbore pockets, slots and grooves included); a brief
or model that is wrong in the mouth, the slot or the position by a small amount must stay red
in exactly the right check.
"""

from __future__ import annotations

import pytest

from cadai_core.brief import Hole, Mouth, Slot
from cadai_core.contracts import CheckStatus
from cadai_core.verify import verify_numeric

from .conftest import status_map
from .refparts import brief_of, build_part, user


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    return tmp_path_factory.mktemp("refparts")


def _gate(part, brief):
    return verify_numeric(brief, part.measurements, part.features, part.stl)


def _bad(gate) -> dict[str, str]:
    return {c.id: c.message for c in gate.checks if c.status is not CheckStatus.PASSED}


def _failed(gate) -> set[str]:
    return {c.id for c in gate.checks if c.status is CheckStatus.FAILED}


def _m(kind, dia=None, depth=None, angle=None) -> Mouth:
    return Mouth(
        kind=kind,
        diameter=user(dia) if dia is not None else None,
        depth=user(depth) if depth is not None else None,
        angle_deg=angle,
    )


# ------------------------------------------------------------------ 04 cable clip


def _clip(x=0.0):
    holes = (Hole(id="screw", diameter=user(4.0), position=(x, -11, 3)),)
    return brief_of((20, 22, 8), (-10, -16, 0), holes=holes, features_exhaustive=True)


def test_p04_ring_bore_is_not_an_extra_hole(out):
    part = build_part("04", out)
    gate = _gate(part, _clip())
    assert not _bad(gate).keys() & {c.id for c in gate.checks if c.id.startswith(("hole", "holes"))}
    st = status_map(gate)
    assert st["holes.extra"] == "passed" and st["hole.screw.through"] == "passed"


def test_p04_half_mm_shift_is_caught(out):
    part = build_part("04", out)
    assert "hole.screw.position" in _failed(_gate(part, _clip(x=0.5)))


# ------------------------------------------------------------------ 06 countersunk plate

HOLES06 = [(24, 14), (-24, 14), (24, -14), (-24, -14)]


def _plate06(dia=9.0, z=6.0, dx=0.0):
    holes = tuple(
        Hole(
            id=f"h{i}",
            diameter=user(4.5),
            position=(x + (dx if i == 0 else 0), y, z),
            mouth=_m("countersink", dia, 2.25, 90),
        )
        for i, (x, y) in enumerate(HOLES06)
    )
    return brief_of((60, 40, 6), (-30, -20, 0), holes=holes, features_exhaustive=True)


def test_p06_countersunk_holes_pass_with_position_on_the_entry_face(out):
    part = build_part("06", out)
    gate = _gate(part, _plate06())
    assert not _bad(gate), _bad(gate)


def test_p06_wrong_countersink_diameter_stays_red(out):
    part = build_part("06", out)
    assert "hole.h0.mouth" in _failed(_gate(part, _plate06(dia=8.0)))


def test_p06_half_mm_shift_stays_red(out):
    part = build_part("06", out)
    assert "hole.h0.position" in _failed(_gate(part, _plate06(dx=0.5)))


def test_p06_cylinder_start_is_not_the_position(out):
    # the old behaviour measured Z=3.75, where the cylinder begins: a brief that wrote that
    # (not the entry face) is wrong and must say so with both causes in the hint
    part = build_part("06", out)
    gate = _gate(part, _plate06(z=3.75))
    bad = next(c for c in gate.checks if c.id == "hole.h0.position")
    assert bad.status is CheckStatus.FAILED
    assert "rerun analysis" in bad.fix_hint and "BUILD" in bad.fix_hint


# ------------------------------------------------------------------ 21 living hinge


def _hinge():
    holes = tuple(
        Hole(id=f"h{i}", diameter=user(4.0), position=(x, y, 4))
        for i, (x, y) in enumerate([(20, 10), (-20, 10), (20, -10), (-20, -10)])
    )
    return brief_of((60, 40, 4), (-30, -20, 0), holes=holes, features_exhaustive=True)


def test_p21_groove_half_cylinder_is_not_a_hole(out):
    part = build_part("21", out)
    gate = _gate(part, _hinge())
    assert not _bad(gate), _bad(gate)


def test_p21_shifted_hole_stays_red(out):
    part = build_part("21", out, shift=0.5)
    assert "hole.h0.position" in _failed(_gate(part, _hinge()))


# ------------------------------------------------------------------ 22 insert boss plate


def _boss22(insert_dia=4.2, chamfer_dia=5.0):
    holes = tuple(
        Hole(id=f"c{i}", diameter=user(3.4), position=(x, y, 3))
        for i, (x, y) in enumerate([(25, 15), (-25, 15), (25, -15), (-25, -15)])
    ) + (
        Hole(
            id="insert",
            diameter=user(insert_dia),
            position=(-15, 0, 13),
            through=False,
            depth=user(6.0),
            mouth=_m("chamfer", chamfer_dia, 0.4),
        ),
        Hole(
            id="insert_pilot",
            diameter=user(2.5),
            position=(-15, 0, 7),
            through=False,
            depth=user(2.0),
        ),
        Hole(
            id="screw",
            diameter=user(2.5),
            position=(15, 0, 13),
            through=False,
            depth=user(8.0),
        ),
    )
    return brief_of((60, 40, 13), (-30, -20, 0), holes=holes, features_exhaustive=True)


def test_p22_chamfered_blind_pocket_and_pilot_pass(out):
    part = build_part("22", out)
    gate = _gate(part, _boss22())
    assert not _bad(gate), _bad(gate)


def test_p22_wrong_chamfer_and_diameter_stay_red(out):
    part = build_part("22", out)
    gate = _gate(part, _boss22(insert_dia=4.6, chamfer_dia=5.8))
    assert {"hole.insert.diameter", "hole.insert.mouth"} <= _failed(gate)


def test_p22_shifted_screw_hole_stays_red(out):
    part = build_part("22", out, shift=0.5)
    assert "hole.screw.position" in _failed(_gate(part, _boss22()))


# ------------------------------------------------------------------ 24 M3 countersunk plate


def _plate24(cs_dia=6.7, slot_w=5.5):
    holes = tuple(
        Hole(
            id=f"m3_{i}",
            diameter=user(3.4),
            position=(-25, y, 6),
            mouth=_m("countersink", cs_dia, 1.65, 90),
        )
        for i, y in enumerate([10, -10])
    ) + (Hole(id="m4", diameter=user(4.5), position=(0, 0, 6)),)
    slots = (
        Slot(
            id="m5",
            width=user(slot_w),
            length=user(13.5),
            position=(25, 0, 6),
            direction=(0, 1, 0),
        ),
    )
    return brief_of((70, 40, 6), (-35, -20, 0), holes=holes, slots=slots, features_exhaustive=True)


def test_p24_countersinks_and_oblong_pass(out):
    part = build_part("24", out)
    gate = _gate(part, _plate24())
    assert not _bad(gate), _bad(gate)
    assert status_map(gate)["slot.m5.width"] == "passed"


def test_p24_without_slots_the_oblong_is_no_extra_hole(out):
    part = build_part("24", out)
    brief = _plate24()
    ex = brief.expectations.model_copy(update={"slots": ()})
    gate = verify_numeric(
        brief.model_copy(update={"expectations": ex}), part.measurements, part.features, part.stl
    )
    assert status_map(gate)["holes.extra"] == "passed"


def test_p24_wrong_slot_width_and_countersink_stay_red(out):
    part = build_part("24", out)
    gate = _gate(part, _plate24(cs_dia=6.2, slot_w=6.5))
    assert {"hole.m3_0.mouth", "slot.m5.width"} <= _failed(gate)


def test_p24_shifted_countersunk_hole_stays_red(out):
    part = build_part("24", out, shift=0.5)
    assert "hole.m3_0.position" in _failed(_gate(part, _plate24()))


# ------------------------------------------------------------------ 25 chain fillet block


def _block25(width=8.0, rim=10.0, x=0.0):
    slots = (
        Slot(
            id="slot",
            width=user(width),
            length=user(22.0),
            position=(x, 0, 16),
            direction=(1, 0, 0),
            mouth=_m("fillet", rim, 1.0),
        ),
    )
    return brief_of((60, 40, 16), (-30, -20, 0), slots=slots, features_exhaustive=True)


def test_p25_rim_filleted_slot_passes(out):
    part = build_part("25", out)
    gate = _gate(part, _block25())
    assert not _bad(gate), _bad(gate)


def test_p25_wrong_width_rim_and_position_stay_red(out):
    part = build_part("25", out)
    gate = _gate(part, _block25(width=7.0, rim=8.0))
    assert {"slot.slot.width", "slot.slot.mouth"} <= _failed(gate)
    shifted = build_part("25", out, shift=0.5)
    assert "slot.slot.position" in _failed(_gate(shifted, _block25()))


def test_unlisted_full_hole_is_a_warning_unless_exhaustive(out):
    part = build_part("21", out)
    brief = _hinge()
    ex = brief.expectations.model_copy(update={"holes": brief.expectations.holes[:3]})
    soft = ex.model_copy(update={"features_exhaustive": False})
    g_soft = verify_numeric(
        brief.model_copy(update={"expectations": soft}), part.measurements, part.features, part.stl
    )
    extra = next(c for c in g_soft.checks if c.id == "holes.extra")
    assert extra.status is CheckStatus.FAILED and extra.required is False
    assert "özet mi eksik" in extra.message and "Ø4,00" in extra.message
    assert f"Modelde özetin saymadığı {extra.actual} özellik var" in extra.message
    assert isinstance(extra.actual, int) and extra.actual >= 1  # the count the report quotes
    assert not any(c.id == "holes.extra" for c in g_soft.blocking)
    g_hard = verify_numeric(
        brief.model_copy(update={"expectations": ex}), part.measurements, part.features, part.stl
    )
    assert any(c.id == "holes.extra" for c in g_hard.blocking)
