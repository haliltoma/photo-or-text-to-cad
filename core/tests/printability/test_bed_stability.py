"""Build volume, first layer, stability, warping and layer height."""

from __future__ import annotations

import pytest
import trimesh

from cadai_core.printability import analyze
from cadai_core.printing import FindingKind, Severity

from . import _parts as P

K = FindingKind


def test_300mm_cube_fits_no_orientation(run):
    rep = run(P.box(300, 300, 300))
    f = P.one(rep, K.BUILD_VOLUME)
    assert f.severity is Severity.BLOCKING
    assert "Hiçbir yön" in f.message
    assert all(not o.fits for o in rep.orientations)
    assert not rep.chosen.fits
    # the least-overflowing orientation is shown: no orientation overflows less than the chosen
    assert all(rep.chosen.score <= o.score + 1e-9 for o in rep.orientations)


def test_long_bar_fits_flat_but_not_standing(run):
    bar = P.box(240, 30, 30)
    flat = run(bar, orientation=P.modelled())
    assert P.kinds(flat, K.BUILD_VOLUME) == [] and flat.chosen.fits
    standing = run(bar, orientation=P.at_rpy((0, 90, 0)))
    f = P.one(standing, K.BUILD_VOLUME)
    assert f.value == pytest.approx(20, abs=0.01)  # 240 - 220 along Z
    assert "Z ekseninde 20,0 mm" in f.message
    auto = run(bar)
    assert auto.chosen.fits and auto.chosen.height_mm <= 30.01  # lies down by itself


def test_bar_longer_than_the_bed_fits_diagonally(run):
    rep = run(P.box(300, 20, 20))  # 300 > 250 but the bed diagonal is 326 mm
    assert P.kinds(rep, K.BUILD_VOLUME) == []
    assert rep.chosen.rpy_deg[2] != 0  # the yaw is part of the orientation


def test_tall_thin_bar_is_unstable_and_gets_a_brim_suggestion(run):
    rep = run(P.box(5, 5, 80), orientation=P.modelled())
    f = P.one(rep, K.STABILITY)
    assert f.severity is Severity.WARNING
    assert f.value == pytest.approx(16, rel=0.01)
    assert f.threshold == 8.0
    keys = {s.change.get("key") for s in rep.suggestions if s.kind.value == "setting"}
    assert {"brim_type", "brim_width"} <= keys
    assert "brim_type" not in rep.overrides  # a warning, not a requirement


def test_sphere_touches_the_bed_in_a_point_and_needs_a_brim(run):
    rep = run(trimesh.creation.icosphere(subdivisions=3, radius=10), orientation=P.modelled())
    f = P.one(rep, K.BED_CONTACT)
    assert f.severity is Severity.NEEDS_SETTING
    assert f.value == pytest.approx(0, abs=1.0)
    assert rep.overrides["brim_type"] == "outer_only"
    assert rep.overrides["brim_width"] >= 5


def test_solid_block_has_good_contact(run):
    rep = run(P.box(40, 40, 10), orientation=P.modelled())
    assert P.kinds(rep, K.BED_CONTACT) == [] and P.kinds(rep, K.STABILITY) == []


def test_centre_of_mass_outside_contact_is_reported(run):
    # a heavy head on a narrow foot, head offset sideways
    part = P.union(
        P.box(10, 10, 5), P.box(10, 10, 30, at=(0, 0, 5)), P.box(60, 20, 20, at=(0, 0, 35))
    )
    rep = run(part, orientation=P.modelled())
    ids = {f.id for f in P.kinds(rep, K.STABILITY)}
    assert "stability.2" in ids


def test_layer_height_rules_come_from_the_profile(run):
    part = P.box(20, 20, 10)
    ok = run(part, orientation=P.modelled())
    assert P.kinds(ok, K.LAYER_HEIGHT) == []
    warn = run(part, orientation=P.modelled(), lim=P.limits(layer_height_mm=0.36))
    f = P.one(warn, K.LAYER_HEIGHT)
    assert f.severity is Severity.WARNING and f.threshold == pytest.approx(0.32)
    blocked = run(part, orientation=P.modelled(), lim=P.limits(layer_height_mm=0.5))
    assert P.one(blocked, K.LAYER_HEIGHT).severity is Severity.BLOCKING
    assert blocked.overrides["layer_height"] == pytest.approx(0.2)


def _plate():
    return P.box(150, 100, 3)


def test_warping_depends_on_the_material_class(run):
    abs_ = P.one(run(_plate(), setup=P.setup("Generic ABS"), orientation=P.modelled()), K.WARPING)
    assert abs_.severity is Severity.WARNING and not abs_.approximate
    assert abs_.value == pytest.approx(180.3, abs=0.5)
    assert abs_.threshold == 80.0
    pla = P.one(run(_plate(), setup=P.setup("Generic PLA"), orientation=P.modelled()), K.WARPING)
    assert pla.severity is Severity.INFO and not pla.approximate
    odd = P.one(run(_plate(), setup=P.setup("Mystery 9"), orientation=P.modelled()), K.WARPING)
    assert odd.approximate and "bilinmiyor" in odd.message


def test_small_or_round_bases_do_not_warp(run):
    assert (
        P.kinds(run(P.box(40, 40, 3), setup=P.setup("ABS"), orientation=P.modelled()), K.WARPING)
        == []
    )
    disc = P.cylinder(60, 3, sections=128)  # big but round: no sharp corner
    assert P.kinds(run(disc, setup=P.setup("ABS"), orientation=P.modelled()), K.WARPING) == []


def test_open_mesh_gives_one_mesh_finding_and_nothing_else(tmp_path):
    m = P.box(20, 20, 20)
    m.update_faces([i for i in range(len(m.faces)) if i not in (3, 4)])
    p = P.save(m, tmp_path, "open")
    rep = analyze(p, P.setup(), P.limits(layer_height_mm=0.5))  # would also trip layer height
    assert [f.kind for f in rep.findings] == [K.MESH]
    assert rep.findings[0].severity is Severity.BLOCKING
    assert "su geçirmez değil" in rep.findings[0].message
    assert rep.blocking and rep.overrides == {}


def test_unreadable_file_is_a_mesh_finding(tmp_path):
    p = tmp_path / "junk.stl"
    p.write_text("not an stl")
    rep = analyze(p, P.setup(), P.limits())
    assert [f.kind for f in rep.findings] == [K.MESH]
