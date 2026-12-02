"""Tests of the sharper referee and of the expert tier (parts 19-30).

(1) The new checks (sections, ray_thickness, surface_points, center_of_mass, topology) are
    exercised on synthetic meshes with known answers.
(2) The original 18 parts are judged identically by the frozen v1 referee and by the new one
    (full verbose output, good and broken models).
(3) Every expert reference passes its own expected file at fine, medium and coarse tessellation.
(4) Deliberately broken variants fail; the subtle ones are proven to slip past the frozen v1
    referee and to be caught by one of the new checks.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from functools import cache
from pathlib import Path

import numpy as np
import pytest
import trimesh
from build123d import export_stl

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "reference"))
import validate  # noqa: E402
import test_validate as tv  # noqa: E402  (shared cache of the legacy builds)

REF_DIR = HERE / "reference"
OUT = HERE / ".build" / "pytest_expert"
OUT.mkdir(parents=True, exist_ok=True)
ALL_IDS = sorted(p.stem for p in REF_DIR.glob("[0-9][0-9]-*.py"))
LEGACY_IDS = [p for p in ALL_IDS if int(p[:2]) <= 18]
EXPERT_IDS = [p for p in ALL_IDS if int(p[:2]) >= 19]
NEW_KEYS = validate.EXTRA_CHECKS
TESS = {"fine": (0.002, 0.05), "medium": (0.02, 0.1), "coarse": (1.0, 0.2)}


@cache
def v1():
    spec = importlib.util.spec_from_file_location("validate_v1", HERE / "legacy" / "validate_v1.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@cache
def ref_module(part_id):
    return tv.ref_module(part_id)


@cache
def expected(part_id):
    return validate.load_expected(part_id)


@cache
def built(part_id, variant="ok", level="fine"):
    mod = ref_module(part_id)
    tol, ang = getattr(mod, "TESS", {}).get(level, TESS[level])
    kwargs = {"ok": {}, "shift": {"shift": 2.0}, "drop": {"drop": True}}.get(variant)
    if kwargs is None:
        kwargs = mod.VARIANTS[variant]
    path = OUT / f"{part_id}.{variant}.{level}.stl"
    export_stl(mod.build(**kwargs), str(path), tolerance=tol, angular_tolerance=ang)
    return path


def run(part_id, stl):
    return validate.evaluate(expected(part_id), stl, verbose=True)


def old_run(part_id, stl):
    return v1().evaluate(expected(part_id), stl, verbose=True)


def mesh_of(part_id, variant="ok", level="fine"):
    return trimesh.load(str(built(part_id, variant, level)), file_type="stl", force="mesh")


def save(mesh, name):
    path = OUT / name
    mesh.export(str(path))
    return path


# ================================================================ (1) referee unit tests
def _plate_with_hole():
    """40x30x10 block, centred XY, Z 0..10, with a blind Ø6 hole from the top, 6 deep."""
    outer = trimesh.creation.box(extents=(40, 30, 10))
    outer.apply_translation([0, 0, 5])
    hole = trimesh.creation.cylinder(radius=3, height=6, sections=128)
    hole.apply_translation([0, 0, 7])
    import manifold3d  # noqa: F401  (boolean backend shipped with the bench)
    return trimesh.boolean.difference([outer, hole], engine="manifold")


def test_section_area_and_perimeter_of_plain_block():
    m = trimesh.creation.box(extents=(40, 30, 10))
    area, perim = validate.section_measure(m, {"origin": [0, 0, 1.3], "normal": [0, 0, 1]})
    assert area == pytest.approx(1200) and perim == pytest.approx(140)
    # any plane: the section normal sign must not matter
    area2, _ = validate.section_measure(m, {"origin": [0, 0, 1.3], "normal": [0, 0, -1]})
    assert area2 == pytest.approx(1200)


def test_section_sees_a_hole_and_a_blind_hole_only_where_it_exists():
    m = _plate_with_hole()
    top = validate.section_measure(m, {"origin": [0, 0, 8], "normal": [0, 0, 1]})
    low = validate.section_measure(m, {"origin": [0, 0, 2], "normal": [0, 0, 1]})
    assert top[0] == pytest.approx(1200 - np.pi * 9, abs=0.2)
    assert top[1] == pytest.approx(140 + 2 * np.pi * 3, abs=0.1)
    assert low[0] == pytest.approx(1200)


def test_section_window_clips_area_and_perimeter():
    m = _plate_with_hole()
    e = {"origin": [0, 0, 8], "normal": [0, 0, 1], "u": [1, 0, 0]}
    inside_hole = validate.section_measure(m, {**e, "window": [-2, -2, 2, 2]})
    assert inside_hole == pytest.approx((0.0, 0.0), abs=1e-6)  # window entirely inside the hole
    around = validate.section_measure(m, {**e, "window": [-5, -5, 5, 5]})
    assert around[0] == pytest.approx(100 - np.pi * 9, abs=0.1)
    assert around[1] == pytest.approx(2 * np.pi * 3, abs=0.05)
    edge = validate.section_measure(m, {**e, "window": [10, -5, 30, 5]})  # window sticks out past the +X face (x=20)
    assert edge[0] == pytest.approx(10 * 10, abs=1e-6) and edge[1] == pytest.approx(10, abs=1e-6)
    rotated = validate.section_measure(m, {"origin": [0, 0, 8], "normal": [0, 0, 1], "u": [0.6, 0.8, 0],
                                           "window": [-5, -5, 5, 5]})
    assert rotated[0] == pytest.approx(100 - np.pi * 9, abs=0.1)


def test_section_in_a_vertical_plane():
    m = _plate_with_hole()
    # XZ plane at y=0.37 (chord of the hole at that y is 2*sqrt(9-0.37^2))
    a, p = validate.section_measure(m, {"origin": [0, 0.37, 0], "normal": [0, -1, 0], "u": [1, 0, 0]})
    chord = 2 * np.sqrt(9 - 0.37 ** 2)
    assert a == pytest.approx(40 * 10 - chord * 6, abs=0.05)


def test_ray_profile_wall_gap_wall_and_clear_ray():
    a = trimesh.creation.box(extents=(10, 10, 10))
    b = trimesh.creation.box(extents=(10, 10, 10))
    b.apply_translation([10.4, 0, 0])  # 0.4 mm gap
    m = trimesh.util.concatenate([a, b])
    got = validate.ray_profiles(m, [{"origin": [-20, 0.3, 0.2], "dir": [1, 0, 0]},
                                    {"origin": [-20, 0.3, 30], "dir": [1, 0, 0]}])
    assert got[0]["profile"] == pytest.approx([10, 0.4, 10], abs=1e-6)
    assert got[0]["first"] == pytest.approx(15, abs=1e-6)
    assert got[1] == {"profile": [], "first": None}


def test_ray_profile_survives_a_ray_along_a_mesh_edge():
    m = trimesh.creation.box(extents=(10, 10, 10))
    got = validate.ray_profiles(m, [{"origin": [-20, 5, 5], "dir": [1, 0, 0]}])  # exactly on an edge
    assert got[0]["profile"] == pytest.approx([10], abs=1e-6)


def test_genus_counts_through_holes_not_blind_holes():
    assert validate.genus_total(trimesh.creation.box(extents=(1, 1, 1))) == 0
    assert validate.genus_total(_plate_with_hole()) == 0  # blind hole
    outer = trimesh.creation.box(extents=(40, 30, 10))
    hole = trimesh.creation.cylinder(radius=3, height=20, sections=64)
    import manifold3d  # noqa: F401
    thru = trimesh.boolean.difference([outer, hole], engine="manifold")
    assert validate.genus_total(thru) == 1
    cube = trimesh.creation.box(extents=(1, 1, 1))
    cube.apply_translation([100, 0, 0])
    assert validate.genus_total(trimesh.util.concatenate([thru, cube])) == 1


def test_new_checks_appear_only_when_the_expected_file_asks_for_them():
    for pid in LEGACY_IDS[:3]:
        res = run(pid, tv.built(pid))
        assert set(res["checks"]) == set(validate.CHECKS)
    for pid in EXPERT_IDS:
        res = run(pid, built(pid))
        assert set(res["checks"]) > set(validate.CHECKS)
        assert set(res["checks"]) <= set(validate.CHECKS) | set(NEW_KEYS)


# ================================================================ (2) the 18 old parts: unchanged
@pytest.mark.parametrize("part_id", LEGACY_IDS)
def test_legacy_good_models_judged_identically(part_id):
    for stl in (tv.built(part_id), tv.built(part_id, "ok", 1.0, 0.2)):
        assert run(part_id, stl) == old_run(part_id, stl)


@pytest.mark.parametrize("variant", ["shift", "drop"])
@pytest.mark.parametrize("part_id", LEGACY_IDS)
def test_legacy_broken_models_judged_identically(part_id, variant):
    stl = tv.built(part_id, variant)
    new, old = run(part_id, stl), old_run(part_id, stl)
    assert new == old and not new["pass"]


@pytest.mark.parametrize("part_id", LEGACY_IDS)
def test_legacy_open_scaled_and_moved_meshes_judged_identically(part_id):
    base = trimesh.load(str(tv.built(part_id)), file_type="stl", force="mesh")
    moved = base.copy(); moved.apply_translation([1.0, 0, 0])
    scaled = base.copy(); t = np.eye(4); t[0, 0] = 1.03; t[0, 3] = base.bounds[0][0] * (1 - 1.03); scaled.apply_transform(t)
    opened = base.copy(); keep = np.ones(len(opened.faces), bool); keep[:: max(1, len(opened.faces) // 6)] = False
    opened.update_faces(keep); opened.remove_unreferenced_vertices()
    for name, m in (("moved", moved), ("scaled", scaled), ("opened", opened)):
        stl = save(m, f"{part_id}.legacy.{name}.stl")
        assert run(part_id, stl) == old_run(part_id, stl), name


def test_legacy_cli_output_shape_is_unchanged():
    pid = LEGACY_IDS[0]
    stl = tv.built(pid, "shift")
    proc = subprocess.run([sys.executable, str(HERE / "validate.py"), pid, str(stl)], capture_output=True, text=True)
    old_line = json.dumps(v1().evaluate(expected(pid), stl, False), separators=(",", ":"))
    assert proc.stdout.strip() == old_line and proc.returncode == 1


# ================================================================ (3) expert tier: structure
def test_expert_tier_is_parts_19_to_30():
    assert [p[:2] for p in EXPERT_IDS] == [f"{n}" for n in range(19, 31)]
    assert {expected(p)["meta"]["level"] for p in EXPERT_IDS} == {"expert"}


@pytest.mark.parametrize("part_id", EXPERT_IDS)
def test_expert_expected_file_contract(part_id):
    e = expected(part_id)
    assert e["part"] == part_id
    assert len(e["solid_points"]) >= 10 and len(e["void_points"]) >= 9
    assert e["volume"]["value"] > 0 and 0 < e["volume"]["tol_rel"] <= 0.03
    used = [k for k in NEW_KEYS if k in e]
    assert len(used) >= 3, used
    assert "sections" in e and "ray_thickness" in e and len(e["ray_thickness"]) >= 4
    text = (HERE / "parts" / f"{part_id}.md").read_text()
    assert "Z" in text and "mm" in text
    for word in ("solid_points", "void_points", "expected", "profile", "ray_thickness", "referee", "hakem"):
        assert word not in text, word
    mod = ref_module(part_id)
    assert len(mod.VARIANTS) >= 3 and mod.SUBTLE and set(mod.SUBTLE) <= set(mod.VARIANTS)


@pytest.mark.parametrize("part_id", EXPERT_IDS)
def test_expert_expected_in_sync_with_reference(part_id):
    import _expert
    e = expected(part_id)
    fresh = _expert.compute_expected(ref_module(part_id), crosscheck=False)
    assert fresh["volume"] == e["volume"]
    assert np.allclose(fresh["bbox"]["min"], e["bbox"]["min"], atol=0.02) and np.allclose(fresh["bbox"]["max"], e["bbox"]["max"], atol=0.02)
    for key in ("sections", "ray_thickness", "surface_points", "center_of_mass", "topology", "solid_points", "void_points", "components"):
        assert fresh.get(key) == e.get(key), key


ANALYTIC_PARTS = [p for p in EXPERT_IDS if ref_module(p).ANALYTIC is not None] if EXPERT_IDS else []


@pytest.mark.parametrize("part_id", ANALYTIC_PARTS)
def test_expert_analytic_volume_cross_check(part_id):
    m = expected(part_id)["meta"]
    assert abs(m["analytic_vs_brep_rel"]) < 0.005


def test_at_least_half_of_the_expert_parts_have_an_independent_formula():
    assert len(ANALYTIC_PARTS) >= 8, ANALYTIC_PARTS


# ================================================================ (3b) good models pass, any tessellation
@pytest.mark.parametrize("level", list(TESS))
@pytest.mark.parametrize("part_id", EXPERT_IDS)
def test_expert_reference_passes_at_every_tessellation(part_id, level):
    res = run(part_id, built(part_id, "ok", level))
    assert res["pass"], {k: v for k, v in res.items() if k != "details"} | {"bad": _bad(res)}
    assert set(res["checks"].values()) == {"pass"}


def _bad(res):
    d = res["details"]
    out = {}
    for k in ("sections", "ray_thickness", "surface_points"):
        if k in d:
            out[k] = [r for r in d[k] if not r["ok"]]
    for k in ("solid_points", "void_points"):
        if k in d and d[k]["n_fail"]:
            out[k] = d[k]["failed"]
    return out


@pytest.mark.parametrize("part_id", EXPERT_IDS[:3])
def test_inverted_normals_are_tolerated(part_id):
    m = mesh_of(part_id)
    m.invert()
    assert run(part_id, save(m, f"{part_id}.inv.stl"))["pass"]


# ================================================================ (4) broken models fail
@pytest.mark.parametrize("part_id", EXPERT_IDS)
def test_expert_hole_shifted_2mm_is_caught(part_id):
    res = run(part_id, built(part_id, "shift"))
    assert not res["pass"], res


@pytest.mark.parametrize("part_id", EXPERT_IDS)
def test_expert_missing_feature_is_caught(part_id):
    res = run(part_id, built(part_id, "drop"))
    assert not res["pass"], res


@pytest.mark.parametrize("axis", [0, 1, 2])
@pytest.mark.parametrize("part_id", EXPERT_IDS)
def test_expert_dimension_3_percent_larger_is_caught(part_id, axis):
    m = mesh_of(part_id)
    t = np.eye(4); t[axis, axis] = 1.03; t[axis, 3] = m.bounds[0][axis] * (1 - 1.03)
    m.apply_transform(t)
    res = run(part_id, save(m, f"{part_id}.scale{axis}.stl"))
    assert not res["pass"] and "fail" in (res["checks"]["volume"], res["checks"]["bbox"]), res["checks"]


@pytest.mark.parametrize("part_id", EXPERT_IDS)
def test_expert_part_displaced_1mm_is_caught(part_id):
    m = mesh_of(part_id)
    m.apply_translation([1.0, 0, 0])
    assert run(part_id, save(m, f"{part_id}.move.stl"))["checks"]["bbox"] == "fail"


@pytest.mark.parametrize("part_id", EXPERT_IDS)
def test_expert_open_mesh_is_not_checked_and_fails(part_id):
    m = mesh_of(part_id)
    keep = np.ones(len(m.faces), bool)
    keep[:: max(1, len(m.faces) // 6)] = False
    m.update_faces(keep); m.remove_unreferenced_vertices()
    res = run(part_id, save(m, f"{part_id}.open.stl"))
    assert res["pass"] is False and res["checks"]["watertight"] == "fail"
    for k, v in res["checks"].items():
        if k not in ("watertight", "bbox"):
            assert v == "not_checked", (k, v)


@pytest.mark.parametrize("part_id", EXPERT_IDS)
def test_expert_extra_component_is_caught(part_id):
    m = mesh_of(part_id)
    extra = m.copy(); extra.apply_translation([0, 0, m.extents[2] + 10])
    res = run(part_id, save(trimesh.util.concatenate([m, extra]), f"{part_id}.extra.stl"))
    assert res["checks"]["watertight"] == "fail" and not res["pass"]


def _variant_cases():
    return [(p, v) for p in EXPERT_IDS for v in ref_module(p).VARIANTS]


@pytest.mark.parametrize("part_id,variant", _variant_cases())
def test_expert_broken_variant_is_caught(part_id, variant):
    res = run(part_id, built(part_id, variant))
    assert not res["pass"], f"{part_id}/{variant} slipped through"
    if variant in ref_module(part_id).SUBTLE:
        flagged = [k for k in NEW_KEYS if res["checks"].get(k) == "fail"]
        assert flagged, f"{part_id}/{variant}: failed only on {res['checks']}, expected a new check to fire"


@pytest.mark.parametrize("part_id,variant", [(p, v) for p, v in _variant_cases() if v in ref_module(p).SUBTLE])
def test_expert_subtle_variant_slips_past_the_v1_referee(part_id, variant):
    old = old_run(part_id, built(part_id, variant))
    assert old["pass"], f"{part_id}/{variant} is not subtle: v1 referee already fails {old['checks']}"


@pytest.mark.parametrize("part_id", EXPERT_IDS)
def test_expert_every_part_has_a_variant_only_the_new_checks_catch(part_id):
    assert ref_module(part_id).SUBTLE


# ================================================================ honest modeller meshes (OpenSCAD, $fn = 32)
SCAD_DIR = HERE / "fixtures" / "openscad"
OPENSCAD = HERE / "tools" / "openscad" / "OpenSCAD.app" / "Contents" / "MacOS" / "OpenSCAD"
SCAD_PARTS = sorted(p.stem for p in SCAD_DIR.glob("*.scad"))
# one realistic mistake per model: (text in the .scad, replacement)
SCAD_MISTAKES = {
    "19-snap-fit-latch": ("translate([-1, -5, 5]) cube([2, 10, 16]);", "translate([-1.2, -5, 5]) cube([2.4, 10, 16]);"),
    "20-print-in-place-pin": ("cylinder(d = 8.6, h = 12)", "cylinder(d = 8.2, h = 12)"),
    "21-living-hinge-plate": ("translate([0, -21, 2]) rotate", "translate([0, -21, 2.3]) rotate"),
    "22-insert-boss-plate": ("cylinder(d = 4.2, h = 7)", "cylinder(d = 4.6, h = 7)"),
    "23-compound-angle-block": ("tdir(22, 40)", "tdir(22.8, 40)"),
    "24-m3-countersunk-plate": ("cylinder(d = 4.5, h = 8);\n  translate([0, 0, -0.1]) cylinder(r = 3.6 / cos(30)",
                                "cylinder(d = 4.5, h = 8);\n  translate([0, 0, -0.1]) rotate(30) cylinder(r = 3.6 / cos(30)"),
    "27-square-round-adapter": ("duct([[0, 40, 4], [15, 34, 10], [30, 28, 13.5]])", "duct([[0, 40, 4], [16, 34, 10], [30, 28, 13.5]])"),
    "29-ribbed-vented-tray": ("cube([1.6, 52, 12])", "cube([2.0, 52, 12])"),
    "30-datum-bracket": ("translate([9 * cos(a), 20 + 9 * sin(a), -1])", "translate([9.4 * cos(a), 20 + 9.4 * sin(a), -1])"),
}


def _openscad(scad: Path, out: Path):
    subprocess.run([str(OPENSCAD), "--backend=manifold", "-o", str(out), str(scad)], check=True, capture_output=True)


@pytest.mark.skipif(not OPENSCAD.exists(), reason="bundled OpenSCAD not available")
@pytest.mark.parametrize("part_id", SCAD_PARTS)
def test_honest_openscad_model_passes(part_id, tmp_path):
    """False-positive guard: an independent hand-written OpenSCAD model with $fn = 32 (the coarsest mesh
    the protocol allows, vertices at angle 0) must pass every check, tight section/ray tolerances included."""
    out = tmp_path / f"{part_id}.stl"
    _openscad(SCAD_DIR / f"{part_id}.scad", out)
    res = run(part_id, out)
    assert res["pass"], {k: v for k, v in res.items() if k != "details"} | {"bad": _bad(res)}


@pytest.mark.skipif(not OPENSCAD.exists(), reason="bundled OpenSCAD not available")
@pytest.mark.parametrize("part_id", sorted(SCAD_MISTAKES))
def test_openscad_model_with_a_realistic_mistake_fails(part_id, tmp_path):
    old, new = SCAD_MISTAKES[part_id]
    text = (SCAD_DIR / f"{part_id}.scad").read_text()
    assert old in text, "mutation does not apply"
    scad = tmp_path / f"{part_id}.scad"
    scad.write_text(text.replace(old, new))
    out = tmp_path / f"{part_id}.stl"
    _openscad(scad, out)
    assert not run(part_id, out)["pass"]


# ================================================================ CLI
def cli(*args):
    return subprocess.run([sys.executable, str(HERE / "validate.py"), *args], capture_output=True, text=True)


def test_cli_expert_default_output_hides_details():
    pid = EXPERT_IDS[0]
    proc = cli(pid.split("-")[0], str(built(pid, "root_r_2" if "root_r_2" in ref_module(pid).VARIANTS else next(iter(ref_module(pid).VARIANTS)))))
    out = proc.stdout.strip()
    assert proc.returncode == 1 and "\n" not in out
    data = json.loads(out)
    assert set(data) == {"part", "pass", "checks"}
    assert set(data["checks"]) > set(validate.CHECKS)
    assert set(data["checks"].values()) <= {"pass", "fail", "not_checked"}
    for word in ("label", "expected", "profile", "tol", "dist", "area"):
        assert word not in out
    assert not any(ch.isdigit() for ch in out.replace(pid, ""))


def test_cli_expert_pass_exit_code():
    pid = EXPERT_IDS[0]
    proc = cli(pid, str(built(pid)), "--verbose")
    assert proc.returncode == 0 and json.loads(proc.stdout)["pass"] is True
