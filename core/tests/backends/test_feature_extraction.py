"""Feature extraction of the analyze worker: compound holes, mouths, slots, invalid shapes.

Runs build123d in-process (the worker code is plain functions); no sandbox involved.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from cadai_core.backends import _w_analyze as W
from cadai_core.backends.api import Feature

b3d = pytest.importorskip("build123d")
from build123d import (
    Align,
    Axis,
    Box,
    Cone,
    Cylinder,
    Face,
    GeomType,
    Plane,
    Pos,
    Rot,
    Shell,
    Solid,
    Vector,
    Wire,
    extrude,
    fillet,
)

MIN = (Align.CENTER, Align.CENTER, Align.MIN)


def feats(shape) -> list[Feature]:
    return [Feature(**f) for f in W.extract_features(shape)]


def holes(shape, **match) -> list[Feature]:
    return [
        f
        for f in feats(shape)
        if f.kind == "cylinder_hole" and all(getattr(f, k) == v for k, v in match.items())
    ]


def plate(h=6.0):
    return Box(60, 40, h, align=MIN)


def test_countersink_does_not_move_the_entry():
    p = plate() - Pos(0, 0, -1) * Cylinder(2.25, 8, align=MIN)
    p -= Pos(0, 0, 3.75) * Cone(2.25, 4.5, 2.25, align=MIN)
    top = [f for f in holes(p) if f.entry and abs(f.entry[2] - 6.0) < 1e-6]
    assert len(top) == 1
    f = top[0]
    assert f.mouth == "countersink" and f.through is True
    assert f.mouth_diameter == pytest.approx(9.0) and f.mouth_depth == pytest.approx(2.25)
    assert f.mouth_angle_deg == pytest.approx(90.0)
    assert f.hole_depth_mm == pytest.approx(6.0)  # entry to the far face, not the cylinder part
    assert f.depth_mm == pytest.approx(3.75)  # legacy value is unchanged


def test_chamfer_vs_countersink_by_size():
    p = plate() - Pos(0, 0, -1) * Cylinder(2.0, 8, align=MIN)
    p -= Pos(0, 0, 5.6) * Cone(2.0, 2.4, 0.4, align=MIN)
    top = next(f for f in holes(p) if f.entry and f.entry[2] > 5)
    assert top.mouth == "chamfer" and top.mouth_diameter == pytest.approx(4.8)


def test_counterbore_is_a_mouth_of_the_narrow_bore_and_the_bore_is_also_matchable_alone():
    p = Box(60, 40, 12, align=MIN) - Pos(0, 0, -1) * Cylinder(2.25, 14, align=MIN)
    p -= Pos(0, 0, 8) * Cylinder(4.0, 5, align=MIN)  # counterbore 4 deep from the top
    top = [f for f in feats(p) if f.kind.startswith("cylinder_hole") and f.entry]
    top = [f for f in top if f.entry[2] > 11]
    assert {f.kind for f in top} == {"cylinder_hole", "cylinder_hole_alt"}
    narrow = next(f for f in top if f.radius_mm == pytest.approx(2.25))
    assert narrow.mouth == "counterbore"
    assert narrow.mouth_diameter == pytest.approx(8.0) and narrow.mouth_depth == pytest.approx(4.0)
    assert narrow.through is True and narrow.hole_depth_mm == pytest.approx(12.0)
    kinds = {f.kind for f in feats(p)}
    assert "cylinder_step" in kinds


def test_blind_hole_with_a_floor_is_not_through():
    p = plate(10) - Pos(0, 0, 4) * Cylinder(2.0, 7, align=MIN)
    (f,) = [f for f in holes(p) if f.entry is not None]
    assert f.through is False and f.entry[2] == pytest.approx(10.0)
    assert f.hole_depth_mm == pytest.approx(6.0)
    assert f.inward == pytest.approx((0, 0, -1))


def test_rim_fillet_is_a_mouth():
    from build123d import fillet

    p = plate() - Pos(0, 0, -1) * Cylinder(2.0, 8, align=MIN)
    rim = [e for e in p.edges() if e.geom_type == GeomType.CIRCLE and abs(e.center().Z - 6) < 1e-6]
    p = fillet(rim, 0.8)
    top = next(f for f in holes(p) if f.entry and f.entry[2] > 5)
    assert top.mouth == "fillet" and top.mouth_diameter == pytest.approx(2 * 2.8)


def test_slot_is_one_slot_and_its_ends_are_not_holes():
    p = plate() - (
        Pos(-4, 0, -1) * Cylinder(2.75, 8, align=MIN)
        + Pos(4, 0, -1) * Cylinder(2.75, 8, align=MIN)
        + Pos(0, 0, -1) * Box(8, 5.5, 8, align=MIN)
    )
    fs = feats(p)
    assert not [f for f in fs if f.kind == "cylinder_hole"]
    slots = [f for f in fs if f.kind == "slot" and f.entry and f.entry[2] > 5]
    assert len(slots) == 1
    s = slots[0]
    assert 2 * s.radius_mm == pytest.approx(5.5) and s.length_mm == pytest.approx(13.5)
    assert abs(s.direction[0]) == pytest.approx(1.0) and s.through is True
    assert s.entry == pytest.approx((0, 0, 6))


def test_groove_half_cylinder_is_not_a_hole():
    p = plate() - Pos(0, 0, 6) * Rot(0, 90, 0) * Cylinder(1.5, 70)
    fs = feats(p)
    assert not [f for f in fs if f.kind in ("cylinder_hole", "slot")]
    assert [f for f in fs if f.kind == "cylinder_partial"]


def test_two_half_faces_make_one_full_hole():
    # a hole cut through two stacked plates is two cylinder faces on one axis
    p = Box(20, 20, 4, align=MIN) + Pos(0, 0, 4) * Box(20, 20, 4, align=MIN)
    p -= Pos(0, 0, -1) * Cylinder(2, 10, align=MIN)
    full = [f for f in holes(p) if f.entry is not None]
    assert full and all(f.hole_depth_mm == pytest.approx(8.0) for f in full)


def test_hole_in_a_curved_surface_keeps_the_legacy_view():
    cyl = Cylinder(10, 30, align=MIN) - Pos(0, 0, 15) * Rot(0, 90, 0) * Cylinder(2, 30)
    f = [f for f in feats(cyl) if f.kind == "cylinder_hole"]
    assert f and all(x.entry is None and x.through is None for x in f)


def test_a_through_hole_is_one_cylinder_hole_and_its_other_end_is_an_alt_view():
    p = plate() - Pos(0, 0, -1) * Cylinder(2.0, 8, align=MIN)
    fs = feats(p)
    assert len([f for f in fs if f.kind == "cylinder_hole"]) == 1
    (alt,) = [f for f in fs if f.kind == "cylinder_hole_alt"]
    (main,) = [f for f in fs if f.kind == "cylinder_hole"]
    assert {main.entry[2], alt.entry[2]} == {0.0, 6.0}
    assert main.entry[2] == pytest.approx(6.0)  # a downward hole is entered from the top


def test_features_json_roundtrip_keys_are_feature_fields():
    p = plate() - Pos(0, 0, -1) * Cylinder(2.0, 8, align=MIN)
    for d in W.extract_features(p):
        Feature(**d)  # extra="forbid": every key the worker writes must exist on Feature
        assert all(
            not (isinstance(v, float) and math.isnan(v)) for v in d.values() if isinstance(v, float)
        )


# ------------------------------------------------------------------ invalid shapes


def test_diagnose_self_intersecting_profile():
    bow = Wire.make_polygon(
        [Vector(0, 0, 0), Vector(10, 10, 0), Vector(10, 0, 0), Vector(0, 10, 0)], close=True
    )
    shape = extrude(Face(bow), 5)
    assert not shape.is_valid
    d = W.diagnose_invalid(shape)
    assert d["kind"] == "self_intersection" and d["location"] == pytest.approx([5, 5, 0], abs=0.6)
    assert "crosses itself" in d["text"]


def test_diagnose_open_shell():
    shell = Shell(Box(10, 10, 10).faces()[:5])
    d = W.diagnose_invalid(Solid(shell))
    assert d["kind"] == "open_shell" and d["count"] == 4 and "not closed" in d["text"]


def test_diagnose_never_raises_on_a_valid_shape():
    d = W.diagnose_invalid(Box(1, 1, 1))
    assert d["kind"] == "other" and d["count"] == 0


# --------------------------------------------------------------------------- 2.8-F3


def _oblique(origin, direction, r=2.5, length=150.0):
    from build123d import Location

    return Location(Plane(origin=origin, z_dir=direction)) * Cylinder(r, length)


def test_an_oblique_hole_enters_where_its_axis_meets_the_face() -> None:
    """Defect 4: the entry is the axis x face-plane point (z = 6), not where the cylinder starts."""
    d = (math.sin(math.radians(28)), 0.0, -math.cos(math.radians(28)))
    p = plate() - _oblique((10, 0, 6), d)
    top = [f for f in holes(p) if f.entry and abs(f.entry[2] - 6.0) < 1e-6]
    assert len(top) == 1
    f = top[0]
    assert f.entry == pytest.approx((10.0, 0.0, 6.0), abs=1e-3)
    assert f.inward == pytest.approx(d, abs=1e-6)
    assert f.through is True
    assert f.hole_depth_mm == pytest.approx(6.0 / math.cos(math.radians(28)), abs=1e-3)
    assert f.entry_note is None


def test_an_oblique_blind_hole_keeps_its_floor() -> None:
    d = (0.0, math.sin(math.radians(20)), -math.cos(math.radians(20)))
    start = (0.0, 0.0, 10.0)
    centre = tuple(start[i] + d[i] * 4.0 for i in range(3))  # 8 mm long, from the face
    p = plate(10.0) - _oblique(centre, d, length=8.0)
    top = [f for f in holes(p) if f.entry and f.entry[2] > 9.9]
    assert len(top) == 1
    assert top[0].entry == pytest.approx(start, abs=1e-3)
    assert top[0].through is False
    assert top[0].hole_depth_mm == pytest.approx(8.0, abs=0.05)


def test_a_corner_hole_takes_the_face_that_owns_most_of_its_rim_and_says_so() -> None:
    """A hole whose mouth is astride the fold between the top face and a chamfer: the entry is
    on the face that owns more of the rim (the top), and the feature carries a note."""
    from build123d import Axis, chamfer

    p = plate()
    edge = p.edges().filter_by(Axis.Y).group_by(Axis.Z)[-1].sort_by(Axis.X)[-1]
    p = chamfer(edge, 3)  # the chamfer plane starts at x = 27, z = 6
    d = (math.sin(math.radians(10)), 0.0, -math.cos(math.radians(10)))
    p -= _oblique((26.5, 0, 6), d, r=2.5, length=40.0)  # tilted, rim on both faces
    top = [f for f in holes(p) if f.entry is not None and f.entry[2] > 5.0]
    assert top, "no entry found"
    assert top[0].entry == pytest.approx((26.5, 0.0, 6.0), abs=1e-3)
    assert top[0].entry_note is not None and "more than one face" in top[0].entry_note


def test_a_hole_in_a_curved_face_has_no_entry_and_no_made_up_one() -> None:
    """Nothing flat to meet: the feature stays without an entry (the check is then not made)."""
    tube = Cylinder(18, 40, align=MIN) - Cylinder(14, 42, align=MIN)
    tube -= Pos(0, 0, 20) * Rot(0, 90, 0) * Cylinder(1.5, 60)
    radial = [f for f in holes(tube) if abs(f.radius_mm - 1.5) < 1e-6]
    assert radial and all(f.entry is None for f in radial)


def test_a_bore_that_opens_into_a_wider_socket_is_through() -> None:
    """Defect 5: through = leaves the material at the far end, into free space or a wider void."""
    body = Cylinder(14, 34, align=MIN)
    body -= Pos(0, 0, -1) * Cylinder(6, 40, align=MIN)  # the narrow bore, all the way
    body -= Pos(0, 0, -1) * Cylinder(9, 9, align=MIN)  # the socket from the bottom, to z = 8
    narrow = [
        f
        for f in feats(body)
        if f.kind in ("cylinder_hole", "cylinder_hole_alt") and f.radius_mm == pytest.approx(6.0)
    ]
    from_top = [f for f in narrow if f.entry and f.entry[2] > 33]
    assert from_top and from_top[0].through is True
    assert from_top[0].hole_depth_mm == pytest.approx(26.0)
    socket = [
        f
        for f in feats(body)
        if f.kind.startswith("cylinder_hole") and f.radius_mm == pytest.approx(9.0)
    ]
    assert socket and socket[0].through is False  # it ends in material (the step), blind
    assert socket[0].hole_depth_mm == pytest.approx(8.0)


# ------------------------------------------------------------------ round 3: inner mouths, windows

REAL = Path(__file__).resolve().parents[1] / "fixtures" / "real_parts"


def _real_model(part: str):
    ns: dict = {}
    exec((REAL / part / "model.py").read_text("utf-8"), ns)  # noqa: S102 - the AI's own source
    return ns["result"]


def rect_slots(shape) -> list[Feature]:
    return [f for f in feats(shape) if f.kind in ("rect_slot", "rect_slot_alt")]


def test_a_hole_that_opens_on_a_post_inside_a_shell_enters_at_the_post_top_not_the_rim() -> None:
    """Round 3, part 29: the corner arc of the shell cavity (R2.8, Z 16..22) shares the axis of
    the screw post's pilot hole. It used to extend the bore up to the rim (Z=22): the hole was
    measured there, 6 mm too high and 6 mm too deep."""
    shape = _real_model("29")
    found = holes(shape)
    assert len(found) == 4
    for f in found:
        assert f.entry is not None and f.entry[2] == pytest.approx(16.0)
        assert f.hole_depth_mm == pytest.approx(10.0) and f.through is False


def test_a_hole_in_the_floor_of_a_pocket_enters_on_that_floor() -> None:
    p = Box(40, 40, 20, align=MIN) - Pos(0, 0, 8) * Box(30, 30, 20, align=MIN)  # pocket floor Z=8
    p -= Pos(0, 0, 2) * Cylinder(2, 7, align=MIN)  # blind hole from the floor, down to Z=2
    f = holes(p)[0]
    assert f.entry[2] == pytest.approx(8.0) and f.hole_depth_mm == pytest.approx(6.0)  # type: ignore[index]
    assert f.through is False


ALL = (Align.MIN, Align.MIN, Align.MIN)


def window_wall(width=2.0, height=12.0, wall=2.0) -> Solid:
    """A 40 x ``wall`` x 30 wall (Y is the thickness) with a through window, sharp corners."""
    return Box(40, wall, 30, align=ALL) - Pos(10, -1, 9) * Box(width, wall + 2, height, align=ALL)


def test_a_rect_window_through_a_wall_is_one_slot_with_both_ends_open() -> None:
    found = rect_slots(window_wall())
    assert len(found) == 2  # the entry view and the other end of the same through cut
    f = next(x for x in found if x.kind == "rect_slot")
    assert 2 * (f.radius_mm or 0) == pytest.approx(2.0) and f.length_mm == pytest.approx(12.0)
    assert f.direction is not None and abs(f.direction[2]) == pytest.approx(1.0)
    assert f.through is True and f.hole_depth_mm == pytest.approx(2.0)
    assert f.entry is not None and f.inward is not None
    assert f.corner_radius_mm == pytest.approx(0.0) and f.shape == "rect"
    centres = {round(x.entry[1], 3) for x in found if x.entry}
    assert centres == {0.0, 2.0}  # the two faces of the wall


def test_a_blind_rect_pocket_has_a_floor_and_a_depth() -> None:
    p = Box(40, 30, 10, align=ALL) - Pos(10, 8, 6) * Box(8, 14, 5, align=ALL)  # floor at Z=6
    (f,) = rect_slots(p)
    assert f.through is False and f.hole_depth_mm == pytest.approx(4.0)
    assert f.inward == pytest.approx((0.0, 0.0, -1.0)) and f.entry[2] == pytest.approx(10.0)  # type: ignore[index]
    assert 2 * (f.radius_mm or 0) == pytest.approx(8.0) and f.length_mm == pytest.approx(14.0)


def test_rounded_corners_of_a_rect_pocket_are_measured() -> None:
    cut = fillet(Box(8, 14, 6, align=ALL).edges().filter_by(Axis.Z), 1.5)
    p = Box(40, 30, 10, align=ALL) - Pos(10, 8, 6) * cut
    (f,) = rect_slots(p)
    assert f.corner_radius_mm == pytest.approx(1.5)
    assert f.length_mm == pytest.approx(14.0)


def test_a_notch_a_rib_and_a_plain_block_are_not_rect_slots() -> None:
    notch = Box(40, 30, 10, align=MIN) - Pos(-1, 8, 6) * Box(
        10, 14, 6, align=MIN
    )  # open at the edge
    assert rect_slots(notch) == []
    assert rect_slots(Box(40, 30, 10, align=ALL)) == []
    rib = Box(40, 30, 4, align=ALL) + Pos(10, 5, 4) * Box(2, 20, 6, align=ALL)
    assert rect_slots(rib) == []


def test_a_window_in_an_inclined_wall_gives_size_but_no_entry_and_no_depth() -> None:
    """The cut is square to Z but the wall is inclined: its ends are not square to the axis, so
    the B-rep gives no entry plane. The size is reported; nothing is made up for the rest."""
    wall = Rot(30, 0, 0) * Box(40, 3, 30, align=ALL)
    shaped = wall - Pos(15, -8, -5) * Box(4, 4, 60, align=ALL)
    found = rect_slots(shaped)
    assert len(found) == 1, "the prismatic cut is still recognised"
    f = found[0]
    assert f.entry is None and f.inward is None and f.through is None
    assert f.hole_depth_mm is None
    assert 2 * (f.radius_mm or 0) == pytest.approx(4.0) and f.length_mm == pytest.approx(4.0)


def test_spherical_dimples_are_counted_once_each() -> None:
    from build123d import Sphere

    p = Box(40, 20, 10, align=MIN)
    for x in (-12, 0, 12):
        p -= Pos(x, 0, 10) * Sphere(2.0)
    pits = [f for f in feats(p) if f.kind == "sphere_pit"]
    assert len(pits) == 3 and all(f.radius_mm == pytest.approx(2.0) for f in pits)
