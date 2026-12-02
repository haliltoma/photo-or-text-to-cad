"""Overhang, bridge, floating islands and the calibration threshold, on analytic parts."""

from __future__ import annotations

import pytest

from cadai_core.printing import FindingKind, Severity

from . import _parts as P

K = FindingKind


@pytest.mark.parametrize(
    ("alpha", "max_deg", "expect_area"),
    [
        (60, 45, True),  # steeper than the limit: the whole sloped face overhangs
        (45, 40, True),
        (40, 31, True),
        (45, 45, False),  # exactly at the limit: self-supporting
        (30, 45, False),
    ],
)
def test_ramp_overhang_area_matches_analytic(run, alpha, max_deg, expect_area):
    rep = run(
        P.ramp(alpha),
        orientation=P.modelled(),
        calibration=P.calibration(max_overhang_deg=max_deg),
    )
    found = P.kinds(rep, K.OVERHANG)
    if not expect_area:
        assert found == []
        return
    f = found[0]
    expected = P.ramp_area(alpha)
    assert f.value == pytest.approx(expected, rel=0.03)  # exact normals: only float noise
    assert f.unit == "mm2"
    assert f.severity is Severity.NEEDS_SETTING
    assert sum(r.measure for r in f.regions) == pytest.approx(expected, rel=0.03)


def test_t_profile_overhangs_on_both_sides(run):
    rep = run(P.t_part(), orientation=P.modelled())
    f = P.one(rep, K.OVERHANG)
    assert f.value == pytest.approx(2 * 15 * 20, rel=0.03)
    assert len(f.regions) == 2
    assert sorted(r.center[0] for r in f.regions) == pytest.approx([7.5, 32.5], abs=0.3)
    # column support estimate: 2 blocks of 15 x 20 x 30
    assert rep.chosen.support_volume_mm3 == pytest.approx(2 * 15 * 20 * 30, rel=0.05)


def _bridge(span: float):
    feet = [P.box(10, 10, 10), P.box(10, 10, 10, at=(10 + span, 0, 0))]
    return P.union(*feet, P.box(20 + span, 10, 5, at=(0, 0, 10)))


def test_bridge_of_20mm_is_found_and_5mm_is_not(run):
    cal = P.calibration(max_bridge_mm=10.0)
    long_ = run(_bridge(20), orientation=P.modelled(), calibration=cal)
    f = P.one(long_, K.BRIDGE)
    assert f.value == pytest.approx(20, abs=0.6)  # one raster cell is 0.2 mm
    assert f.threshold == 10.0
    assert f.approximate  # raster method: stated honestly
    assert f.regions[0].center[2] == pytest.approx(10, abs=0.5)
    short = run(_bridge(5), orientation=P.modelled(), calibration=cal)
    assert P.kinds(short, K.BRIDGE) == []
    assert P.kinds(short, K.OVERHANG) == []  # a short bridge needs no support


def test_very_long_bridge_needs_support_and_support_override(run):
    rep = run(_bridge(40), orientation=P.modelled(), calibration=P.calibration(max_bridge_mm=10))
    f = P.one(rep, K.BRIDGE)
    assert f.severity is Severity.NEEDS_SETTING
    assert rep.overrides["enable_support"] is True


def test_pocket_bridged_across_its_short_side_is_no_bridge(run):
    # a 40 x 8 slot roofed over: the slicer bridges across the 8 mm side
    base = P.box(60, 20, 10)
    roof = P.box(60, 20, 4, at=(0, 0, 10))
    slot = P.box(40, 8, 10, at=(10, 6, 0))
    rep = run(
        P.union(P.difference(base, slot), roof),
        orientation=P.modelled(),
        calibration=P.calibration(max_bridge_mm=10),
    )
    assert P.kinds(rep, K.BRIDGE) == []


def test_island_in_mid_air_is_floating(run):
    post = P.box(10, 10, 40)
    arm = P.box(30, 10, 6, at=(10, 0, 34))
    pin = P.box(4, 4, 14, at=(34, 3, 20))  # hangs from the arm, ends in mid-air
    rep = run(P.union(post, arm, pin), orientation=P.modelled())
    f = P.one(rep, K.FLOATING)
    assert f.severity is Severity.NEEDS_SETTING
    r = f.regions[0]
    assert r.center[0] == pytest.approx(36, abs=1.0)
    assert r.center[2] == pytest.approx(20, abs=1.0)
    assert rep.overrides["enable_support"] is True


def test_inverted_l_overhangs_but_has_no_floating_island(run):
    rep = run(
        P.union(P.box(10, 10, 40), P.box(30, 10, 6, at=(10, 0, 34))), orientation=P.modelled()
    )
    assert P.kinds(rep, K.FLOATING) == []
    assert P.one(rep, K.OVERHANG).value == pytest.approx(30 * 10 - 0, rel=0.03)


def test_calibration_changes_the_verdict_for_the_same_ramp(run):
    part = P.ramp(55)
    strict = run(part, orientation=P.modelled(), calibration=P.calibration(max_overhang_deg=45))
    relaxed = run(part, orientation=P.modelled(), calibration=P.calibration(max_overhang_deg=60))
    assert P.kinds(strict, K.OVERHANG)
    assert P.kinds(relaxed, K.OVERHANG) == []
    assert "enable_support" not in relaxed.overrides
    assert strict.overrides["enable_support"] is True


def test_uncalibrated_threshold_suggests_calibration_and_measured_does_not(run):
    part = P.ramp(60)
    generic = run(part, orientation=P.modelled())
    cal = [s for s in generic.suggestions if s.kind.value == "calibrate"]
    assert len(cal) == 1 and "max_overhang_deg" in cal[0].change["fields"]
    measured = run(
        part,
        orientation=P.modelled(),
        calibration=P.calibration(max_overhang_deg=45, measured=True),
    )
    assert [s for s in measured.suggestions if s.kind.value == "calibrate"] == []


def test_a_loose_unmeasured_calibration_cannot_silence_a_finding(run):
    """measured=false means the conservative defaults, whatever values it carries."""
    from cadai_core.printing import Calibration

    part = P.ramp(55)  # steeper than the 45 degree default, within a (bogus) 60 degree "limit"
    loose = Calibration(
        machine=P.MACHINE, filament=P.ref(P.ProfileKind.FILAMENT, "Generic PLA"),
        max_overhang_deg=60, max_bridge_mm=50, min_clearance_mm=0.1, hole_shrink_mm=0.5,
    )  # fmt: skip
    assert loose.measured is False and loose.max_overhang_deg == 45.0
    assert (loose.max_bridge_mm, loose.min_clearance_mm, loose.hole_shrink_mm) == (10.0, 0.3, 0.0)
    assert P.kinds(run(part, orientation=P.modelled(), calibration=loose), K.OVERHANG)
    measured = P.calibration(max_overhang_deg=60)  # the same number, measured by the user
    assert P.kinds(run(part, orientation=P.modelled(), calibration=measured), K.OVERHANG) == []


def test_measured_values_are_held_to_sensible_bounds():
    import pytest
    from pydantic import ValidationError

    from cadai_core.printing import Calibration

    base = {
        "machine": P.MACHINE,
        "filament": P.ref(P.ProfileKind.FILAMENT, "Generic PLA"),
        "measured": True,
    }
    for bad in (
        {"max_overhang_deg": 85}, {"max_overhang_deg": 20}, {"max_bridge_mm": 200},
        {"max_bridge_mm": 1}, {"min_clearance_mm": 0.01}, {"min_clearance_mm": 2.0},
        {"hole_shrink_mm": 1.0},
    ):  # fmt: skip
        with pytest.raises(ValidationError):
            Calibration(**base, **bad)
    assert Calibration(**base, max_overhang_deg=60, max_bridge_mm=50).measured is True
