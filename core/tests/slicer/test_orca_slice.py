"""Real OrcaSlicer 2.5.3, headless: slicing, overrides, orientation, failures, timeout."""

from __future__ import annotations

import zipfile
from pathlib import Path

import numpy as np
import psutil
import pytest
import trimesh

from cadai_core.backends.api import ProfileKind as K
from cadai_core.backends.api import ProfileRef, SliceRequest
from cadai_core.slicer.gcode import parse_gcode
from cadai_core.slicer.orca import OrcaSlicerBackend, rotation_matrix

pytestmark = pytest.mark.slow

K2 = {
    "machine": ProfileRef(kind=K.MACHINE, vendor="Creality", name="Creality K2 Pro 0.4 nozzle"),
    "filament": ProfileRef(kind=K.FILAMENT, vendor="Creality", name="Generic PLA @K2 Pro-all"),
    "process": ProfileRef(
        kind=K.PROCESS, vendor="Creality", name="0.20mm Standard @Creality K2 Pro 0.4 nozzle"
    ),
    "bed_type": "Textured PEI Plate",
}


def request(model: Path, **kw) -> SliceRequest:
    return SliceRequest(model=str(model), **{**K2, **kw})


def box(tmp_path: Path, name: str, extents) -> Path:
    p = tmp_path / f"{name}.stl"
    trimesh.creation.box(extents).export(p)
    return p


def no_orca_children() -> list[str]:
    return [p.name() for p in psutil.Process().children(recursive=True)]


def test_cube_slices_and_report_matches_the_gcode(backend, cube_stl, tmp_path):
    req = request(cube_stl)
    res = backend.slice(req, tmp_path / "out")
    assert res.ok, res.error
    assert res.slicer_version == "2.5.3" == backend.version()
    g = Path(res.gcode)
    assert g.is_file() and g.suffix == ".gcode" and res.project_3mf
    assert zipfile.is_zipfile(res.project_3mf)
    rep = res.report
    # 20 mm / 0.2 mm; the K2 Pro PLA profile; numbers confirmed by reading the file by hand
    assert rep.layers == 100 and not rep.support_used
    assert rep.print_time_s > 300 and 1000 < rep.filament_mm < 1500 and 3 < rep.filament_g < 4.5
    eff = rep.effective
    assert eff["nozzle_temperature"] == 220 and eff["nozzle_temperature_initial_layer"] == 220
    assert eff["bed_temperature"] == 50 and eff["curr_bed_type"] == "Textured PEI Plate"
    assert eff["layer_height"] == 0.2 and eff["layer_height_observed"] == 0.2
    assert eff["filament_max_volumetric_speed"] == 12
    assert (
        10.8 <= eff["max_volumetric_speed_observed_mm3_s"] <= 13.2
    )  # saturates the 12 mm3/s limit
    assert eff["retraction_length"] == 0.8
    facts = parse_gcode(g)
    assert facts.layers == rep.layers and facts.filament_mm == rep.filament_mm
    assert backend.verify(req, res) == ()
    assert not no_orca_children()
    assert not list((tmp_path / "out" / ".slice-work").glob("profiles")), (
        "temp profile bundle left behind"
    )


def test_oriented_part_is_rotated_before_slicing(backend, tmp_path):
    part = box(tmp_path, "post", (10, 10, 40))  # standing 40 mm tall
    upright = backend.slice(request(part), tmp_path / "a")
    lying = backend.slice(request(part, orientation_rpy_deg=(90, 0, 0)), tmp_path / "b")
    assert upright.ok and lying.ok, (upright.error, lying.error)
    assert upright.report.layers == 200  # 40 / 0.2
    assert lying.report.layers == 50  # now 10 mm tall: roll 90 deg about X laid it on its side
    bbox = lying.report.effective["bbox_xy"]
    assert bbox[3] - bbox[1] == pytest.approx(40, abs=1.0) and bbox[2] - bbox[0] == pytest.approx(
        10, abs=1.0
    )
    assert backend.verify(request(part, orientation_rpy_deg=(90, 0, 0)), lying) == ()


def test_rotation_matrix_conventions():
    z = rotation_matrix((0, 0, 90)) @ np.array([1.0, 0, 0])
    assert z == pytest.approx([0, 1, 0], abs=1e-12)  # yaw turns +X into +Y
    x = rotation_matrix((90, 0, 0)) @ np.array([0, 0, 1.0])
    assert x == pytest.approx([0, -1, 0], abs=1e-12)  # roll turns +Z into -Y
    both = rotation_matrix((90, 0, 90)) @ np.array([0, 0, 1.0])
    assert both == pytest.approx([1, 0, 0], abs=1e-12)  # roll first, then yaw about the fixed Z


def test_allowed_overrides_show_up_in_the_gcode(backend, cube_stl, tmp_path):
    overrides = {
        "layer_height": 0.16,
        "wall_loops": 3,
        "sparse_infill_density": 30,
        "sparse_infill_pattern": "gyroid",
        "brim_width": 6,
        "brim_type": "outer_only",
        "enable_support": True,
        "speed_scale": 0.5,
    }
    req = request(cube_stl, overrides=overrides)
    res = backend.slice(req, tmp_path / "o")
    assert res.ok, res.error
    eff = res.report.effective
    assert eff["layer_height"] == 0.16 and eff["layer_height_observed"] == 0.16
    assert res.report.layers == 125  # 20 / 0.16
    assert eff["wall_loops"] == 3 and eff["sparse_infill_density"] == "30%"
    assert eff["sparse_infill_pattern"] == "gyroid" and eff["brim_width"] == 6
    assert eff["brim_type"] == "outer_only" and eff["enable_support"] == 1
    # speeds halved: the K2 Pro profile has outer wall 200 mm/s
    assert eff["outer_wall_speed"] == 100 and eff["inner_wall_speed"] == 150
    assert backend.verify(req, res) == ()
    plain = backend.slice(request(cube_stl), tmp_path / "p")
    assert res.report.print_time_s > plain.report.print_time_s * 1.3  # slower speeds, finer layers


def test_supports_on_an_overhang_are_reported_and_attributed(backend, tmp_path):
    stem = trimesh.creation.cylinder(radius=4, height=12)
    stem.apply_translation([0, 0, 6])
    cap = trimesh.creation.box((30, 30, 4))
    cap.apply_translation([0, 0, 14])
    mushroom = trimesh.util.concatenate([stem, cap])
    mushroom.apply_translation([0, 0, -mushroom.bounds[0][2]])
    p = tmp_path / "mushroom.stl"
    mushroom.export(p)
    on = backend.slice(
        request(p, overrides={"enable_support": True, "support_type": "normal(auto)"}),
        tmp_path / "on",
    )
    off = backend.slice(request(p, overrides={"enable_support": False}), tmp_path / "off")
    assert on.ok and off.ok, (on.error, off.error)
    assert on.report.support_used and on.report.support_filament_mm > 50
    assert not off.report.support_used and off.report.support_filament_mm == 0
    assert on.report.filament_mm > off.report.filament_mm
    assert on.report.effective["support_filament"] == 0  # 0 = the printing filament
    assert (
        backend.verify(
            request(p, overrides={"enable_support": True, "support_type": "normal(auto)"}), on
        )
        == ()
    )


@pytest.mark.parametrize(
    ("overrides", "needle"),
    [
        ({"machine_start_gcode": "G28"}, "izin verilmeyen"),
        ({"nozzle_temperature": 250}, "izin verilmeyen"),
        ({"layer_height": 0.9}, "aralık"),
        ({"wall_loops": 99}, "aralık"),
    ],
)
def test_disallowed_overrides_are_rejected_before_any_slicing(
    backend, cube_stl, tmp_path, overrides, needle
):
    res = backend.slice(request(cube_stl, overrides=overrides), tmp_path / "x")
    assert not res.ok and needle in res.error
    assert res.gcode is None and not list((tmp_path / "x").glob("*.gcode"))


def test_broken_models_give_a_readable_reason(backend, tmp_path):
    garbage = tmp_path / "garbage.stl"
    garbage.write_bytes(b"this is not a mesh at all \x00\x01\x02" * 20)
    empty = tmp_path / "empty.stl"
    empty.write_bytes(b"")
    ascii_empty = tmp_path / "ascii.stl"
    ascii_empty.write_text("solid nothing\nendsolid nothing\n")
    for p in (garbage, empty, ascii_empty):
        res = backend.slice(request(p), tmp_path / f"o_{p.stem}")
        assert not res.ok and ("okunamadı" in res.error or "boş" in res.error), (p.name, res.error)
    missing = backend.slice(request(tmp_path / "nope.stl"), tmp_path / "o_missing")
    assert not missing.ok and "yok" in missing.error


def test_part_larger_than_the_bed_is_refused_with_dimensions(backend, tmp_path):
    big = box(tmp_path, "big", (400, 20, 20))
    res = backend.slice(request(big), tmp_path / "o")
    assert not res.ok and "sığmıyor" in res.error and "400" in res.error
    tall = box(tmp_path, "tall", (20, 20, 400))
    assert "sığmıyor" in backend.slice(request(tall), tmp_path / "o2").error


def test_bed_type_must_be_an_enum_name_and_profiles_must_be_compatible(backend, cube_stl, tmp_path):
    res = backend.slice(request(cube_stl, bed_type="Smooth PEI"), tmp_path / "a")
    assert not res.ok and "enum adı" in res.error
    prusa_proc = ProfileRef(kind=K.PROCESS, vendor="Prusa", name="0.20mm SPEED @MK4S 0.4")
    res = backend.slice(request(cube_stl, process=prusa_proc), tmp_path / "b")
    assert not res.ok and "uyumlu değil" in res.error
    assert backend.compatible(K2["machine"], K2["filament"], K2["process"]) is True
    assert backend.compatible(K2["machine"], K2["filament"], prusa_proc) is False


def test_timeout_kills_the_slicer_and_reports_it(backend, cube_stl, tmp_path):
    res = backend.slice(request(cube_stl), tmp_path / "t", timeout_s=0.05)
    assert not res.ok and "zaman aşımı" in res.error
    assert res.gcode is None
    assert not [n for n in no_orca_children() if "rca" in n]


def test_user_profiles_slice_like_system_profiles(real_manager, library, cube_stl, tmp_path):
    from cadai_core.slicer.profiles import ProfileLibrary

    lib = ProfileLibrary(library.root, library.tag, tmp_path / "user")
    fil = lib.save_user_profile(
        K.FILAMENT,
        "K2 PLA 212",
        {"nozzle_temperature": ["212"], "nozzle_temperature_initial_layer": ["214"]},
        inherits=K2["filament"],
    )
    proc = lib.save_user_profile(
        K.PROCESS, "K2 fine", {"layer_height": "0.12"}, inherits=K2["process"]
    )
    b = OrcaSlicerBackend(real_manager.resolve_install(real_manager.status().active), lib)
    req = request(cube_stl, filament=fil, process=proc)
    res = b.slice(req, tmp_path / "u")
    assert res.ok, res.error
    assert res.report.effective["nozzle_temperature"] == 212
    assert res.report.effective["nozzle_temperature_initial_layer"] == 214
    assert (
        res.report.effective["layer_height"] == 0.12 and res.report.layers == 166
    )  # 20 / 0.12 = 166.7 layers, the last partial one is dropped
    assert b.verify(req, res) == ()


def test_a_very_deep_output_folder_still_slices(backend, cube_stl, tmp_path):
    """Windows' 260-character path limit: OrcaSlicer is not long-path aware, so the backend
    works in a short folder and copies the results back (a plain no-op elsewhere)."""
    deep = tmp_path
    for _ in range(9):
        deep = deep / ("a_rather_long_folder_name_" + "x" * 12)
    res = backend.slice(request(cube_stl), deep / "out")
    assert res.ok, res.error
    assert Path(res.gcode).is_file() and Path(res.gcode).parent == deep / "out"
    assert res.project_3mf and Path(res.project_3mf).is_file()
