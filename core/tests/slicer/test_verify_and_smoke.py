"""verify() catches what exit code 0 cannot; the smoke test passes 2.5.3 and fails 2.4.2."""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from cadai_core.backends.api import ProfileKind as K
from cadai_core.backends.api import ProfileRef, SliceReport, SliceResult
from cadai_core.slicer.smoke import SMOKE_SETS, SetResult, SmokeResult, golden_compare, run_smoke

from .test_orca_slice import request

pytestmark = pytest.mark.slow

_BAD = os.environ.get("CADAI_SLICER_BAD_APP", "")
# A path that cannot exist when the variable is unset, so the negative test is skipped, not run on ".".
BAD_APP = Path(_BAD) if _BAD else Path("/nonexistent/OrcaSlicer-2.4.2.app")


def test_verify_is_empty_for_a_correct_slice_and_lists_wrong_filament_settings(
    backend, cube_stl, tmp_path
):
    req = request(cube_stl)
    res = backend.slice(req, tmp_path / "ok")
    assert res.ok and backend.verify(req, res) == ()
    # The same G-code judged against a different filament: temperatures and flow limit disagree.
    petg = ProfileRef(kind=K.FILAMENT, vendor="Creality", name="Generic PETG @K2 Pro-all")
    wrong = request(cube_stl, filament=petg)
    mism = {m.key: m for m in backend.verify(wrong, res)}
    assert "nozzle_temperature" in mism and mism["nozzle_temperature"].expected == 250
    assert mism["nozzle_temperature"].actual == 220
    assert "gcode:nozzle_temperature_commanded" in mism
    assert "filament_max_volumetric_speed" in mism


def test_verify_catches_a_gcode_that_does_not_follow_the_request(backend, cube_stl, tmp_path):
    base = request(cube_stl)
    res = backend.slice(base, tmp_path / "base")
    asked = request(cube_stl, overrides={"layer_height": 0.12, "wall_loops": 4})
    keys = {m.key for m in backend.verify(asked, res)}  # the slice above ignored these overrides
    assert {"layer_height", "wall_loops", "gcode:layer_height"} <= keys
    other_bed = request(cube_stl, bed_type="High Temp Plate")
    assert "curr_bed_type" in {m.key for m in backend.verify(other_bed, res)}


def test_verify_catches_a_tampered_config_dump_and_failed_results(backend, cube_stl, tmp_path):
    req = request(cube_stl)
    res = backend.slice(req, tmp_path / "t")
    g = Path(res.gcode)
    g.write_text(
        re.sub(
            r"^; nozzle_temperature = .*$",
            "; nozzle_temperature = 200",
            g.read_text(),
            flags=re.MULTILINE,
        )
    )
    got = {m.key: m for m in backend.verify(req, res)}
    assert got["nozzle_temperature"].expected == 220 and got["nozzle_temperature"].actual == 200
    failed = backend.verify(req, SliceResult(ok=False, error="boom"))
    assert failed[0].key == "slice" and failed[0].actual == "boom"


def test_verify_covers_the_required_keys(backend, cube_stl, tmp_path):
    from cadai_core.slicer.verify import CHECKS

    keys = {c.key for c in CHECKS}
    for need in (
        "nozzle_temperature",
        "nozzle_temperature_initial_layer",
        "layer_height",
        "initial_layer_print_height",
        "line_width",
        "filament_max_volumetric_speed",
        "wall_loops",
        "sparse_infill_density",
        "enable_support",
        "brim_width",
        "brim_type",
    ):
        assert need in keys, need
    # bed temperatures are checked per plate, both layers
    req = request(cube_stl)
    from cadai_core.slicer.verify import expected_settings

    expected, _, _ = expected_settings(req, backend.library, {})
    assert {"textured_plate_temp", "textured_plate_temp_initial_layer"} <= set(expected)


def test_new_version_passes_the_smoke_test_with_three_or_more_vendors(real_manager):
    res = run_smoke(real_manager.resolve_install("2.5.3"), real_manager.library("v2.5.3"))
    assert res.ok, res.failures()
    assert res.slicer_version == "2.5.3" and res.profile_tag == "v2.5.3"
    assert len({s.label.split("-")[0] for s in res.sets}) >= 3
    assert [s.label for s in res.sets] == [s.label for s in SMOKE_SETS]
    for s in res.sets:
        assert s.ok and not s.mismatches and s.report and s.report.layers == 100, s


def test_manager_smoke_records_the_result_and_status_shows_it(real_manager):
    res = real_manager.smoke("2.5.3")
    assert res.ok
    st = real_manager.status()
    assert st.active == "2.5.3" and st.last_smoke and st.last_smoke.ok
    assert st.last_smoke.result.sets[0].report.effective["nozzle_temperature"] == 220
    assert "2.4.2" in st.known_bad


@pytest.mark.skipif(
    not BAD_APP.exists(), reason=f"2.4.2 yüklü değil ({BAD_APP}); negatif test koşturulamaz"
)
def test_installed_2_4_2_FAILS_the_smoke_test_and_can_never_be_activated(real_manager):
    ident = real_manager.add_external(BAD_APP)
    assert ident == "ext-2.4.2"
    res = real_manager.smoke(ident)
    assert res.slicer_version == "2.4.2" and not res.ok
    failures = res.failures()
    print("\n--- 2.4.2 smoke failures (real output) ---\n" + "\n".join(failures))
    # the exit code was 0 and a G-code was produced; only the settings read back give it away
    k2 = next(s for s in res.sets if s.label == "creality-k2pro")
    by_key = {m.key: m for m in k2.mismatches}
    assert (
        by_key["nozzle_temperature"].expected == 220 and by_key["nozzle_temperature"].actual == 200
    )
    assert (
        by_key["filament_max_volumetric_speed"].expected == 12
        and by_key["filament_max_volumetric_speed"].actual == 2
    )
    assert "gcode:nozzle_temperature_commanded" in by_key
    assert any(not s.ok for s in res.sets if s.label != "creality-k2pro")
    act = real_manager.activate(ident)
    assert not act.ok and "bilinen kötü" in act.reason
    st = real_manager.status()
    assert st.active == "2.5.3"  # the good version stays active
    assert st.last_activation_error and st.last_activation_error["version"] == ident
    with pytest.raises(Exception, match="bilinen kötü"):
        real_manager.install("2.4.2")


def _result(version, **eff_changes):
    base = SliceReport(
        print_time_s=1000,
        filament_mm=1200,
        filament_g=3.6,
        layers=100,
        support_used=False,
        effective={
            "nozzle_temperature": 220.0,
            "nozzle_temperature_initial_layer": 220.0,
            "bed_temperature": 50.0,
            "layer_height": 0.2,
        },
    )
    return base, version


def _smoke(version, report):
    return SmokeResult(
        slicer_version=version,
        profile_tag="t",
        ok=True,
        at="x",
        sets=[SetResult(label="a", ok=True, report=report)],
    )


def test_golden_comparison_flags_unexpected_differences_only():
    old, _ = _result("1")
    same = _smoke(
        "2", old.model_copy(update={"print_time_s": 1090, "filament_mm": 1150})
    )  # +9%, -4%
    assert golden_compare(_smoke("1", old), same) == []
    slower = _smoke("2", old.model_copy(update={"print_time_s": 1150}))  # +15%
    w = golden_compare(_smoke("1", old), slower)
    assert len(w) == 1 and "print_time_s" in w[0] and "+15%" in w[0]
    hotter = _smoke(
        "2", old.model_copy(update={"effective": {**old.effective, "nozzle_temperature": 225.0}})
    )
    w = golden_compare(_smoke("1", old), hotter)
    assert w == ["a: nozzle_temperature 220.0 -> 225.0"]  # temperatures must match exactly
    fewer = _smoke("2", old.model_copy(update={"layers": 99, "filament_mm": 600}))
    assert len(golden_compare(_smoke("1", old), fewer)) == 2


def test_smoke_against_previous_version_attaches_golden_warnings(real_manager):
    prev = _smoke(
        "2.5.2", SliceReport(print_time_s=500, filament_mm=1200, layers=100, support_used=False)
    )
    prev.sets[0].label = "creality-k2pro"
    res = run_smoke(
        real_manager.resolve_install("2.5.3"), real_manager.library("v2.5.3"), previous=prev
    )
    assert res.ok and res.golden_against == "2.5.2"
    assert any("print_time_s" in w for w in res.golden_warnings)  # 500 s vs ~971 s


def test_real_dmg_install_into_a_fresh_home_mounts_copies_and_detaches(test_home, tmp_path):
    """The full install path on macOS: verify sha256, mount read-only, copy, detach, clear quarantine."""
    import shutil
    import subprocess

    from cadai_core.slicer._http import Http
    from cadai_core.slicer.manager import SlicerManager

    dmgs = list((test_home / "slicers" / "downloads").glob("OrcaSlicer_Mac_universal_V2.5.3.dmg"))
    if not dmgs:
        pytest.skip("2.5.3 DMG önbellekte yok")
    home = tmp_path / "home"
    (home / "slicers" / "downloads").mkdir(parents=True)
    (home / "slicers" / "downloads" / dmgs[0].name).symlink_to(dmgs[0].resolve())
    m = SlicerManager(home, http=Http(test_home / "cache"))
    try:
        r = m.install("2.5.3")
        assert r.verification == "published" and not r.already_installed
        meta = (m.layout.version_dir("2.5.3") / "install.json").read_text()
        assert '"codesign_verify": "ok"' in meta and "Notarized Developer ID" in meta
        inst = m.resolve_install("2.5.3")
        assert inst.binary.name == "OrcaSlicer" and inst.binary.is_file()
        xattrs = subprocess.run(
            ["xattr", "-p", "com.apple.quarantine", str(inst.root / "OrcaSlicer.app")],
            capture_output=True,
            text=True,
            check=False,
        )
        assert xattrs.returncode != 0  # no quarantine flag left
        info = subprocess.run(
            ["hdiutil", "info"], capture_output=True, text=True, check=False
        ).stdout
        assert "OrcaSlicer_Mac_universal" not in info  # image detached
    finally:
        shutil.rmtree(home, ignore_errors=True)
