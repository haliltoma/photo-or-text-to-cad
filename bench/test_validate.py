"""Referee self-tests.

(a) every reference model's STL passes its own expected values (also with a coarse,
    modeller-quality tessellation),
(b) deliberately broken variants are rejected: one hole moved 2 mm, one dimension +3 %,
    one feature removed, an open mesh.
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

REF_DIR = HERE / "reference"
OUT = HERE / ".build" / "pytest"
OUT.mkdir(parents=True, exist_ok=True)
# The original 18-part set. The expert tier (19+) is covered by test_expert.py.
PART_IDS = sorted(p.stem for p in REF_DIR.glob("[0-9][0-9]-*.py") if int(p.stem[:2]) <= 18)


@cache
def ref_module(part_id: str):
    spec = importlib.util.spec_from_file_location(f"ref_{part_id.replace('-', '_')}", REF_DIR / f"{part_id}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@cache
def built(part_id: str, variant: str = "ok", tol: float = 0.002, ang: float = 0.05) -> Path:
    mod = ref_module(part_id)
    kwargs = {"ok": {}, "shift": {"shift": 2.0}, "drop": {"drop": True}}[variant]
    part = mod.build(**kwargs)
    path = OUT / f"{part_id}.{variant}.{tol}.{ang}.stl"
    export_stl(part, str(path), tolerance=tol, angular_tolerance=ang)
    return path


def expected(part_id):
    return validate.load_expected(part_id)


def run(part_id, stl):
    return validate.evaluate(expected(part_id), stl, verbose=True)


def save_mesh(mesh, name):
    path = OUT / name
    mesh.export(str(path))
    return path


# ---------------------------------------------------------------- set structure
def test_set_has_18_parts_6_per_level():
    assert len(PART_IDS) == 18
    levels = [expected(i)["meta"]["level"] for i in PART_IDS]
    assert {l: levels.count(l) for l in ("easy", "medium", "hard")} == {"easy": 6, "medium": 6, "hard": 6}


@pytest.mark.parametrize("part_id", PART_IDS)
def test_expected_file_contract(part_id):
    e = expected(part_id)
    assert e["part"] == part_id
    assert len(e["solid_points"]) >= 4 and len(e["void_points"]) >= 4
    assert e["volume"]["value"] > 0 and 0 < e["volume"]["tol_rel"] <= 0.03
    assert (HERE / "parts" / f"{part_id}.md").exists(), "missing part description"
    text = (HERE / "parts" / f"{part_id}.md").read_text()
    assert "Z" in text and "mm" in text
    # the file given to the modeller must not carry the answer key
    for word in ("solid_points", "void_points", "expected"):
        assert word not in text


@pytest.mark.parametrize("part_id", PART_IDS)
def test_expected_in_sync_with_reference(part_id):
    e = expected(part_id)
    part = ref_module(part_id).build()
    assert part.volume == pytest.approx(e["volume"]["value"], rel=1e-5)
    bb = part.bounding_box()
    assert np.allclose([bb.min.X, bb.min.Y, bb.min.Z], e["bbox"]["min"], atol=0.02)
    assert np.allclose([bb.max.X, bb.max.Y, bb.max.Z], e["bbox"]["max"], atol=0.02)


NO_CLOSED_FORM = {"13-vented-enclosure", "14-fluted-knob"}  # fillet+shell / flute-through-fillet: no practical formula


@pytest.mark.parametrize("part_id", [p for p in PART_IDS if p not in NO_CLOSED_FORM])
def test_analytic_volume_cross_check(part_id):
    m = expected(part_id)["meta"]
    assert m["analytic_volume"] is not None
    assert abs(m["analytic_vs_brep_rel"]) < 0.005


def test_only_expected_parts_lack_closed_form():
    missing = {p for p in PART_IDS if expected(p)["meta"]["analytic_volume"] is None}
    assert missing == NO_CLOSED_FORM


# ---------------------------------------------------------------- (a) good models pass
@pytest.mark.parametrize("part_id", PART_IDS)
def test_reference_passes(part_id):
    res = run(part_id, built(part_id))
    assert res["pass"], res
    assert set(res["checks"].values()) == {"pass"}


@pytest.mark.parametrize("part_id", PART_IDS)
def test_coarse_tessellation_still_passes(part_id):
    """A modeller's mesh is much coarser than ours (~30 segments per circle)."""
    res = run(part_id, built(part_id, "ok", 1.0, 0.2))
    assert res["pass"], res


@pytest.mark.parametrize("part_id", PART_IDS[:3])
def test_inverted_normals_are_tolerated(part_id):
    m = trimesh.load(str(built(part_id)), file_type="stl", force="mesh")
    m.invert()
    assert run(part_id, save_mesh(m, f"{part_id}.inv.stl"))["pass"]


# ---------------------------------------------------------------- (b) broken models fail
@pytest.mark.parametrize("part_id", PART_IDS)
def test_hole_shifted_2mm_is_caught(part_id):
    res = run(part_id, built(part_id, "shift"))
    assert not res["pass"], res
    assert "fail" in (res["checks"]["solid_points"], res["checks"]["void_points"]), res["checks"]


@pytest.mark.parametrize("part_id", PART_IDS)
def test_missing_feature_is_caught(part_id):
    res = run(part_id, built(part_id, "drop"))
    assert not res["pass"], res
    assert "fail" in (res["checks"]["solid_points"], res["checks"]["void_points"], res["checks"]["volume"]), res["checks"]


@pytest.mark.parametrize("axis", [0, 1, 2])
@pytest.mark.parametrize("part_id", PART_IDS)
def test_dimension_3_percent_larger_is_caught(part_id, axis):
    m = trimesh.load(str(built(part_id)), file_type="stl", force="mesh")
    lo = m.bounds[0][axis]
    t = np.eye(4)
    t[axis, axis] = 1.03
    t[axis, 3] = lo * (1 - 1.03)  # scale about the min face
    m.apply_transform(t)
    res = run(part_id, save_mesh(m, f"{part_id}.scale{axis}.stl"))
    assert not res["pass"], res
    assert "fail" in (res["checks"]["volume"], res["checks"]["bbox"]), res["checks"]


@pytest.mark.parametrize("part_id", PART_IDS)
def test_part_displaced_1mm_is_caught(part_id):
    m = trimesh.load(str(built(part_id)), file_type="stl", force="mesh")
    m.apply_translation([1.0, 0, 0])
    res = run(part_id, save_mesh(m, f"{part_id}.move.stl"))
    assert res["checks"]["bbox"] == "fail"


@pytest.mark.parametrize("part_id", PART_IDS)
def test_open_mesh_is_not_checked_and_fails(part_id):
    m = trimesh.load(str(built(part_id)), file_type="stl", force="mesh")
    keep = np.ones(len(m.faces), bool)
    keep[:: max(1, len(m.faces) // 6)] = False  # punch several holes in the skin
    m.update_faces(keep)
    m.remove_unreferenced_vertices()
    res = run(part_id, save_mesh(m, f"{part_id}.open.stl"))
    assert res["pass"] is False
    assert res["checks"]["watertight"] == "fail"
    for k in ("volume", "solid_points", "void_points"):
        assert res["checks"][k] == "not_checked"


def test_two_components_fail_integrity():
    a = trimesh.load(str(built(PART_IDS[0])), file_type="stl", force="mesh")
    b = a.copy()
    b.apply_translation([0, 0, 50])
    both = trimesh.util.concatenate([a, b])
    res = run(PART_IDS[0], save_mesh(both, "two.stl"))
    assert res["checks"]["watertight"] == "fail" and not res["pass"]


def test_wrong_part_is_rejected():
    res = run(PART_IDS[1], built(PART_IDS[0]))
    assert not res["pass"]


def test_unreadable_file(tmp_path):
    f = tmp_path / "junk.stl"
    f.write_text("not an stl")
    res = validate.evaluate(expected(PART_IDS[0]), f)
    assert res["pass"] is False and set(res["checks"].values()) == {"not_checked"}


# ---------------------------------------------------------------- CLI contract
def cli(*args):
    return subprocess.run([sys.executable, str(HERE / "validate.py"), *args], capture_output=True, text=True)


def test_cli_default_output_hides_details():
    pid = PART_IDS[0]
    proc = cli(pid.split("-")[0], str(built(pid, "shift")))
    out = proc.stdout.strip()
    assert proc.returncode == 1 and "\n" not in out
    data = json.loads(out)
    assert set(data) == {"part", "pass", "checks"}
    assert set(data["checks"]) == {"watertight", "volume", "bbox", "solid_points", "void_points"}
    assert set(data["checks"].values()) <= {"pass", "fail", "not_checked"}
    # no coordinates, labels or expected numbers leak into the default line
    assert "label" not in out and "expected" not in out and "rim" not in out


def test_cli_verbose_and_pass_exit_code():
    pid = PART_IDS[0]
    proc = cli(pid, str(built(pid)), "--verbose")
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["pass"] is True and "details" in data


def test_cli_verbose_names_failed_points():
    pid = PART_IDS[0]
    data = json.loads(cli(pid, str(built(pid, "shift")), "--verbose").stdout)
    assert data["details"]["void_points"]["n_fail"] + data["details"]["solid_points"]["n_fail"] > 0


def test_cli_unknown_part():
    proc = cli("99", "x.stl")
    assert proc.returncode == 2 and json.loads(proc.stdout)["pass"] is False
