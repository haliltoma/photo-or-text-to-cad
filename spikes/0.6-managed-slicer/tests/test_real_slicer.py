"""Tests against real OrcaSlicer binaries. Profile JSONs come from the git cache (.cache) or the net."""

import pytest

from conftest import BAD_APP

from slicer_manager import manager, state
from slicer_manager.stl import write_cube_stl

pytestmark = pytest.mark.slicer


def test_smoke_passes_on_new_version(new_version):
    res = manager.run_smoke(new_version)
    assert res.ok, res.failures()
    assert {s.label for s in res.scenarios} >= {"creality-k2pro", "prusa-mk4s"}  # two vendors
    for s in res.scenarios:
        assert s.report["time_s"] > 0 and s.report["filament_mm"] > 0 and s.report["layers_counted"] == 100


def test_smoke_FAILS_on_known_bad_2_4_2():
    """Mandatory negative control: if this stops failing, the smoke test is too weak."""
    assert BAD_APP.exists(), f"known-bad slicer not found at {BAD_APP} (set ORCA_BAD_APP)"
    res = manager.run_smoke(BAD_APP)
    assert res.slicer_version == "2.4.2"
    assert not res.ok
    creality = next(s for s in res.scenarios if s.label == "creality-k2pro")
    # The slicer exited 0 and produced G-code; only the content comparison catches it.
    assert creality.error is None and creality.checks[0].name == "exit_code" and creality.checks[0].ok
    bad = {c.name: (c.expected, c.actual) for c in creality.checks if not c.ok}
    assert bad["config:nozzle_temperature"] == (220.0, 200.0)
    assert bad["config:filament_max_volumetric_speed"] == (12.0, 2.0)
    assert "body:nozzle_temp_commanded" in bad


def test_activate_new_good_then_bad_keeps_good(tmp_home, new_version):
    ok = manager.activate(new_version)
    assert ok.activated and state.load()["active"]["version"] == new_version.name
    bad = manager.activate(BAD_APP)
    assert not bad.activated and bad.active == new_version.name
    st = state.load()
    assert st["active"]["version"] == new_version.name and "2.4.2" in st["quarantine"]


def test_slice_with_active_version_is_verified(tmp_home, tmp_path, new_version):
    assert manager.activate(new_version).activated
    stl = write_cube_stl(tmp_path / "c.stl")
    out = manager.slice_active(stl, "Prusa", "Prusa MK4S 0.4 nozzle", "0.20mm SPEED @MK4S 0.4",
                               "Generic PLA @Prusa MK4S", "High Temp Plate", tmp_path / "o.gcode")
    assert out["verified"], out["mismatches"]
    assert out["report"]["settings"]["nozzle_temperature_initial_layer"] == "230"
    assert out["report"]["layers_counted"] == 100 and out["provenance"]["slicer_sha256"]
    assert (tmp_path / "o.gcode").exists()


def test_slice_requires_explicit_bed_type(new_version, tmp_path):
    from slicer_manager.slicer import resolve, slice_model
    with pytest.raises(ValueError):
        slice_model(resolve(new_version), tmp_path / "x.stl", tmp_path / "m", tmp_path / "p", [], "", tmp_path)
