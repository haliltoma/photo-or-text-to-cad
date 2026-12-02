"""Wall thickness, small features and small holes."""

from __future__ import annotations

import pytest

from cadai_core.printing import FindingKind, Severity

from . import _parts as P

K = FindingKind


def _open_box(t: float):
    """30 x 30 x 20 box, open on top, wall and floor ``t`` thick."""
    return P.difference(P.box(30, 30, 20), P.box(30 - 2 * t, 30 - 2 * t, 20, at=(t, t, t)))


@pytest.mark.parametrize(
    ("t", "severity"),
    [(0.4, Severity.BLOCKING), (0.8, Severity.WARNING), (1.2, None)],
)
def test_wall_thickness_classes(run, t, severity):
    rep = run(_open_box(t), orientation=P.modelled())
    found = P.kinds(rep, K.THIN_WALL)
    if severity is None:
        assert found == []
        return
    f = found[0]
    assert f.severity is severity
    assert f.value == pytest.approx(t, abs=0.05)
    assert f.threshold == pytest.approx(0.45 if severity is Severity.BLOCKING else 0.9)
    assert 1 <= len(f.regions) <= 8
    assert "ışın" in f.method and not f.approximate


def test_wall_thresholds_follow_the_profile_line_width(run):
    # a 0.8 mm wall is a warning at 0.45 mm lines but clean at 0.35 mm lines (2 x 0.35 = 0.7)
    part = _open_box(0.8)
    assert P.kinds(run(part, orientation=P.modelled()), K.THIN_WALL)
    thin_nozzle = P.limits(line_width_mm=0.35, nozzle_diameter_mm=0.3)
    assert P.kinds(run(part, orientation=P.modelled(), lim=thin_nozzle), K.THIN_WALL) == []


def test_thin_wall_gets_a_measured_design_hint(run):
    rep = run(_open_box(0.8), orientation=P.modelled())
    s = next(s for s in rep.suggestions if s.id.startswith("design.thin_wall"))
    assert "0,80 → 1,20 mm" in s.change["hint"]
    assert s.change["station"] in ("build", "analysis")
    assert s.id in P.one(rep, K.THIN_WALL).suggestion_ids


def test_thin_pin_is_a_small_feature_not_a_wall(run):
    part = P.union(P.box(30, 30, 5), P.cylinder(0.15, 12, at=(15, 15, 5), sections=24))
    rep = run(part, orientation=P.modelled())
    f = P.one(rep, K.SMALL_FEATURE)
    assert f.severity is Severity.BLOCKING  # 0.3 mm pin < 0.4 mm nozzle
    assert f.value == pytest.approx(0.3, abs=0.05)
    assert P.kinds(rep, K.THIN_WALL) == []


def test_plain_slab_has_neither(run):
    rep = run(P.box(30, 30, 5), orientation=P.modelled())
    assert P.kinds(rep, K.THIN_WALL) == [] and P.kinds(rep, K.SMALL_FEATURE) == []


def test_wedge_tip_is_not_counted_as_a_wall(run):
    # a 20 degree knife edge is thinner than 0.9 mm over its last 2.5 mm but no 'wall'
    assert P.kinds(run(P.ramp(60), orientation=P.modelled()), K.THIN_WALL) == []


def test_small_vertical_hole_is_found_with_its_diameter(run):
    part = P.difference(P.box(40, 40, 10), P.cylinder(0.6, 12, at=(20, 20, -1)))
    rep = run(part, orientation=P.modelled())
    f = P.one(rep, K.SMALL_HOLE)
    assert f.severity is Severity.WARNING
    assert f.value == pytest.approx(1.2, abs=0.1)
    assert f.threshold == 2.0
    assert "dikey" in f.message


def test_big_vertical_hole_is_fine_and_calibration_shrink_counts(run):
    part = P.difference(P.box(40, 40, 10), P.cylinder(1.2, 12, at=(20, 20, -1)))  # 2.4 mm hole
    assert P.kinds(run(part, orientation=P.modelled()), K.SMALL_HOLE) == []
    shrunk = run(part, orientation=P.modelled(), calibration=P.calibration(hole_shrink_mm=0.5))
    # the finding's value is the effective diameter: 2.4 - 0.5 = 1.9 mm < 2 mm
    assert P.one(shrunk, K.SMALL_HOLE).value == pytest.approx(1.9, abs=0.1)


def test_small_horizontal_hole_is_found(run):
    part = P.difference(P.box(40, 40, 20), P.cylinder(1.0, 50, axis="x", at=(-5, 20, 10)))
    rep = run(part, orientation=P.modelled())
    f = P.one(rep, K.SMALL_HOLE)
    assert "yatay" in f.message
    assert f.value == pytest.approx(2.0, abs=0.15)
    assert f.threshold == 3.0
