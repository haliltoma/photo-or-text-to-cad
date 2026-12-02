"""Correctness of build(): volume and bounding box against closed-form values, features,
parameter overrides. Sources live in ``sources.py``."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from cadai_core.backends.api import BuildResult, Feature
from cadai_core.backends.build123d_backend import Build123dBackend

from . import sources as S

PI = math.pi

# name, source, params, volume, bbox_min, bbox_max
CASES = [
    (
        "plate_with_holes",
        S.PLATE,
        None,
        60 * 40 * 5 - 4 * PI * 3**2 * 5,
        (-30, -20, 0),
        (30, 20, 5),
    ),
    (
        "l_bracket",
        S.L_BRACKET,
        None,
        40 * 30 * 3 + 3 * 30 * 40 - 3 * 30 * 3 - 2 * PI * 2.5**2 * 3,
        (0, 0, 0),
        (40, 30, 40),
    ),
    ("open_top_shell", S.SHELL, None, 40 * 30 * 20 - 36 * 26 * 18, (-20, -15, 0), (20, 15, 20)),
    (
        "revolved_tube",
        S.TUBE_REVOLVE,
        None,
        PI * (15**2 - 10**2) * 8,
        (-15, -15, 0),
        (15, 15, 8),
    ),
    (
        "filleted_box",
        S.FILLET_BOX,
        None,
        30 * 20 * 10 - 4 * 3**2 * (1 - PI / 4) * 10,
        (-15, -10, 0),
        (15, 10, 10),
    ),
    (
        "plate_with_boss",
        S.BOSS_PLATE,
        None,
        50 * 50 * 5 + PI * 8**2 * 12,
        (-25, -25, 0),
        (25, 25, 17),
    ),
    ("sphere", S.SPHERE, None, 4 / 3 * PI * 12**3, (-12, -12, -12), (12, 12, 12)),
    (
        "bored_rod",
        S.BORED_ROD,
        None,
        PI * (10**2 - 6**2) * 30,
        (-10, -10, 0),
        (10, 10, 30),
    ),
    (
        "cone_frustum",
        S.CONE,
        None,
        PI * 20 / 3 * (10**2 + 10 * 3 + 3**2),
        (-10, -10, 0),
        (10, 10, 20),
    ),
    (
        "plate_overridden",
        S.PLATE,
        {"length": 80.0, "hole_r": 2.0, "thick": 4.0},
        80 * 40 * 4 - 4 * PI * 2**2 * 4,
        (-40, -20, 0),
        (40, 20, 4),
    ),
]


@pytest.fixture(scope="module")
def built(tmp_path_factory) -> dict[str, BuildResult]:
    backend = Build123dBackend()
    results = {}
    for name, src, params, *_ in CASES:
        results[name] = backend.build(src, tmp_path_factory.mktemp(name), params=params)
    return results


@pytest.mark.parametrize("case", CASES, ids=[c[0] for c in CASES])
def test_volume_and_bbox_match_analytic(built, case):
    name, _, _, volume, bmin, bmax = case
    r = built[name]
    assert r.ok, r.error
    m = r.measurements
    assert m is not None
    assert m.volume_mm3 == pytest.approx(volume, rel=1e-5)
    assert m.bbox_min == pytest.approx(bmin, abs=1e-3)
    assert m.bbox_max == pytest.approx(bmax, abs=1e-3)
    assert m.solids == 1
    if name != "sphere":
        # a whole sphere's STL has a zero-area triangle at a pole and is reported open, see
        # test_open_mesh_valid_brep_is_reported_not_watertight
        assert m.mesh_watertight is True


def test_files_are_exported_and_listed(built):
    r = built["plate_with_holes"]
    assert set(r.files) == {"source", "step", "stl", "glb", "mesh_report"}
    for p in r.files.values():
        assert Path(p).is_file() and Path(p).stat().st_size > 0
    assert Path(r.files["glb"]).read_bytes()[:4] == b"glTF"
    assert r.duration_s > 0


def test_stl_volume_agrees_with_brep(built, backend):
    r = built["plate_with_boss"]
    mesh = backend.measure(Path(r.files["stl"]))
    assert mesh.volume_mm3 == pytest.approx(r.measurements.volume_mm3, rel=5e-3)
    assert mesh.mesh_watertight is True


def test_measure_step_matches_build(built, backend):
    r = built["l_bracket"]
    m = backend.measure(Path(r.files["step"]))
    assert m.volume_mm3 == pytest.approx(r.measurements.volume_mm3, rel=1e-9)
    assert m.mesh_watertight is True


def _find(features: tuple[Feature, ...], kind: str, radius: float, xyz, axis, tol=1e-3):
    for f in features:
        if (
            f.kind == kind
            and f.radius_mm == pytest.approx(radius, abs=tol)
            and f.origin == pytest.approx(xyz, abs=tol)
            and f.axis is not None
            and tuple(abs(a) for a in f.axis) == pytest.approx(axis, abs=1e-6)
        ):
            return f
    return None


def test_features_find_plate_holes(built):
    feats = built["plate_with_holes"].features
    holes = [f for f in feats if f.kind == "cylinder_hole"]
    assert len(holes) == 4
    for sx in (-1, 1):
        for sy in (-1, 1):
            f = _find(feats, "cylinder_hole", 3.0, (sx * 20, sy * 10, 2.5), (0, 0, 1))
            assert f is not None, f"hole at ({sx * 20}, {sy * 10}) not found in {holes}"
            assert f.depth_mm == pytest.approx(5.0, abs=1e-3)
    assert not [f for f in feats if f.kind == "cylinder_boss"]


def test_features_find_hole_on_each_bracket_axis(built):
    feats = built["l_bracket"].features
    base = _find(feats, "cylinder_hole", 2.5, (25, 8, 1.5), (0, 0, 1))
    wall = _find(feats, "cylinder_hole", 2.5, (1.5, 15, 25), (1, 0, 0))
    assert base is not None and base.depth_mm == pytest.approx(3.0, abs=1e-3)
    assert wall is not None and wall.depth_mm == pytest.approx(3.0, abs=1e-3)


def test_features_distinguish_boss_from_hole(built):
    boss = built["plate_with_boss"].features
    assert _find(boss, "cylinder_boss", 8.0, (10, -5, 11), (0, 0, 1)) is not None
    assert not [f for f in boss if f.kind == "cylinder_hole"]
    rod = built["bored_rod"].features
    assert _find(rod, "cylinder_hole", 6.0, (0, 0, 15), (0, 0, 1)) is not None
    assert _find(rod, "cylinder_boss", 10.0, (0, 0, 15), (0, 0, 1)) is not None


def test_fillets_and_spheres_are_not_reported_as_holes_or_bosses(built):
    for name in ("filleted_box", "sphere"):
        kinds = {f.kind for f in built[name].features}
        assert kinds <= {"plane", "sphere_bump"}, f"{name}: {kinds}"  # a ball is a bump, never a hole or boss


def test_planar_faces_are_reported(built):
    planes = [f for f in built["open_top_shell"].features if f.kind == "plane"]
    assert any(
        f.axis == pytest.approx((0, 0, 1), abs=1e-6) and f.origin[2] == pytest.approx(2.0)
        for f in planes
    )  # inner floor


def test_features_of_a_mesh_are_empty(built, backend):
    assert backend.features(Path(built["plate_with_holes"].files["stl"])) == ()


def test_features_method_matches_build(built, backend):
    r = built["plate_with_holes"]
    assert backend.features(Path(r.files["step"])) == r.features


def test_parameter_override_changes_the_result(built):
    base, over = built["plate_with_holes"], built["plate_overridden"]
    assert over.measurements.volume_mm3 != pytest.approx(base.measurements.volume_mm3, rel=1e-2)
    assert {f.radius_mm for f in over.features if f.kind == "cylinder_hole"} == {2.0}


def test_unknown_parameter_is_rejected(backend, out):
    r = backend.build(S.PLATE, out, params={"lenght": 50.0})
    assert not r.ok
    assert "unknown parameter" in r.error and "lenght" in r.error and "length" in r.error
    assert r.measurements is None


def test_params_without_params_block_is_rejected(backend, out):
    r = backend.build("from build123d import *\nresult = Box(1,1,1)\n", out, params={"a": 1.0})
    assert not r.ok and "PARAMS" in r.error


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), True, "5"])
def test_non_numeric_parameter_values_are_rejected(backend, out, bad):
    r = backend.build(S.PLATE, out, params={"length": bad})
    assert not r.ok and "finite number" in r.error


def test_mesh_tolerance_is_configurable(tmp_path):
    coarse = Build123dBackend(mesh_tolerance_mm=0.5, mesh_angular_tolerance_rad=0.8)
    fine = Build123dBackend(mesh_tolerance_mm=0.005, mesh_angular_tolerance_rad=0.05)
    rc = coarse.build(S.SPHERE, tmp_path / "c")
    rf = fine.build(S.SPHERE, tmp_path / "f")
    assert Path(rc.files["stl"]).stat().st_size < Path(rf.files["stl"]).stat().st_size
    exact = 4 / 3 * PI * 12**3
    mc = coarse.measure(Path(rc.files["stl"])).volume_mm3
    mf = fine.measure(Path(rf.files["stl"])).volume_mm3
    assert abs(mf - exact) < abs(mc - exact)


def test_build_result_is_pure_data_and_roundtrips(built):
    r = built["l_bracket"]
    assert BuildResult.model_validate_json(r.model_dump_json()) == r


def test_open_mesh_valid_brep_is_delivered_cleaned_and_closed(backend, out):
    """Bench part 14: the raw STL of this valid B-rep is open (a zero-area triangle at a sphere
    pole). The export cleans it, so the file that ships is closed and says so (2.8-F2)."""
    r = backend.build(S.OPEN_MESH_KNOB, out)
    assert r.ok, r.error
    assert r.measurements.mesh_watertight is True
    assert r.measurements.volume_mm3 == pytest.approx(11193.67, rel=1e-4)
    assert backend.measure(Path(r.files["stl"])).mesh_watertight is True
