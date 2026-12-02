"""Inheritance resolver, normalisation, search, compatibility, user profiles: synthetic data."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from cadai_core.backends.api import ProfileKind as K
from cadai_core.backends.api import ProfileRef
from cadai_core.slicer.profiles import (
    Compatibility,
    InheritanceError,
    ProfileError,
    ProfileLibrary,
)

from ._fakes import write_profiles


def ref(kind: K, vendor: str, name: str) -> ProfileRef:
    return ProfileRef(kind=kind, vendor=vendor, name=name)


@pytest.fixture
def lib(tmp_path: Path) -> ProfileLibrary:
    root = write_profiles(
        tmp_path / "sys",
        {
            # machines
            "Acme/machine/fdm_base.json": {
                "name": "fdm_base",
                "type": "machine",
                "instantiation": "false",
                "nozzle_diameter": ["0.4"],
                "printable_area": ["0x0", "200x0", "200x180", "0x180"],
                "printable_height": "190",
                "default_bed_type": "4",
                "printer_notes": "ACME_VENDOR",
                "machine_max_speed_x": ["500", "500"],
                "min_layer_height": ["0.08"],
            },
            "Acme/machine/Acme One 0.4 nozzle.json": {
                "name": "Acme One 0.4 nozzle",
                "type": "machine",
                "inherits": "fdm_base",
                "instantiation": "true",
                "printer_model": "Acme One",
                "printable_height": "210",
            },
            "Acme/machine/Acme One 0.8 nozzle.json": {
                "name": "Acme One 0.8 nozzle",
                "type": "machine",
                "inherits": "fdm_base",
                "instantiation": "true",
                "printer_model": "Acme One",
                "nozzle_diameter": ["0.8"],
            },
            "Acme/machine/Acme One.json": {"name": "Acme One", "type": "machine_model"},
            # processes
            "Acme/process/fdm_process.json": {
                "name": "fdm_process",
                "type": "process",
                "instantiation": "false",
                "layer_height": "0.2",
                "line_width": "110%",
                "wall_loops": "2",
            },
            "Acme/process/0.20mm Standard @Acme.json": {
                "name": "0.20mm Standard @Acme",
                "type": "process",
                "inherits": "fdm_process",
                "instantiation": "true",
                "compatible_printers_condition": "printer_notes=~/.*ACME_VENDOR.*/ and nozzle_diameter[0]==0.4",
            },
            # filaments: shared library in another vendor, include, list
            "OrcaFilamentLibrary/filament/fdm_filament_common.json": {
                "name": "fdm_filament_common",
                "type": "filament",
                "instantiation": "false",
                "nozzle_temperature": ["200"],
                "filament_type": ["PLA"],
                "slow_down_layer_time": "4",
            },
            "OrcaFilamentLibrary/filament/Generic PLA.json": {
                "name": "Generic PLA",
                "type": "filament",
                "inherits": "fdm_filament_common",
                "instantiation": "true",
                "nozzle_temperature": ["220"],
            },
            "Acme/filament/acme_extras.json": {
                "name": "acme_extras",
                "type": "filament",
                "instantiation": "false",
                "nozzle_temperature": ["230"],
                "slow_down_layer_time": "9",
            },
            "Acme/filament/Acme PLA.json": {
                "name": "Acme PLA",
                "type": "filament",
                "inherits": "Generic PLA",
                "include": ["acme_extras"],
                "instantiation": "true",
                "compatible_printers": ["Acme One 0.4 nozzle"],
                "filament_type": ["PETG"],
            },
            # defects
            "Acme/filament/loop_a.json": {
                "name": "loop_a",
                "type": "filament",
                "inherits": "loop_b",
                "instantiation": "true",
            },
            "Acme/filament/loop_b.json": {
                "name": "loop_b",
                "type": "filament",
                "inherits": "loop_a",
            },
            "Acme/filament/orphan.json": {
                "name": "orphan",
                "type": "filament",
                "inherits": "ghost",
                "instantiation": "true",
            },
            # accents
            "Acme/machine/Çelik Şablon İstanbul.json": {
                "name": "Çelik Şablon İstanbul",
                "type": "machine",
                "inherits": "fdm_base",
                "instantiation": "true",
            },
            "Acme/machine/Acme One Pro 0.4 nozzle.json": {
                "name": "Acme One Pro 0.4 nozzle",
                "type": "machine",
                "inherits": "fdm_base",
                "instantiation": "true",
            },
            "Other/machine/fdm_o.json": {
                "name": "fdm_o",
                "type": "machine",
                "instantiation": "false",
            },
            "Other/machine/Other Acme-like.json": {
                "name": "Other Acme-like",
                "type": "machine",
                "inherits": "fdm_o",
                "instantiation": "true",
            },
        },
    )
    return ProfileLibrary(root, "vTest", tmp_path / "user")


def test_inherits_chain_root_first_and_leaf_wins(lib):
    r = lib.resolve(ref(K.MACHINE, "Acme", "Acme One 0.4 nozzle"))
    assert r.chain == ("fdm_base", "Acme One 0.4 nozzle")
    assert r.values["printable_height"] == 210  # child replaced parent's "190"
    assert r.values["printable_area"] == ["0x0", "200x0", "200x180", "0x180"]
    assert "inherits" not in r.values


def test_lists_are_replaced_whole_not_merged(lib):
    r = lib.resolve(ref(K.MACHINE, "Acme", "Acme One 0.8 nozzle"))
    assert r.values["nozzle_diameter"] == [0.8]


def test_include_layers_between_parent_and_own_keys_and_crosses_vendors(lib):
    r = lib.resolve(ref(K.FILAMENT, "Acme", "Acme PLA"))
    # parent chain (OrcaFilamentLibrary) < include < own keys
    assert r.chain == ("fdm_filament_common", "Generic PLA", "acme_extras", "Acme PLA")
    assert r.values["nozzle_temperature"] == [230]  # include beat the inherited 220
    assert r.values["slow_down_layer_time"] == 9
    assert r.values["filament_type"] == ["PETG"]  # own key beat everything
    assert "include" not in r.values


def test_cycle_is_an_explicit_error(lib):
    with pytest.raises(InheritanceError, match="döngü"):
        lib.resolve(ref(K.FILAMENT, "Acme", "loop_a"))


def test_missing_ancestor_names_the_missing_profile(lib):
    with pytest.raises(InheritanceError, match="ghost"):
        lib.resolve(ref(K.FILAMENT, "Acme", "orphan"))


def test_unknown_profile_is_an_error(lib):
    with pytest.raises(ProfileError):
        lib.resolve(ref(K.MACHINE, "Acme", "Nope"))


def test_values_are_type_normalised(lib):
    v = lib.resolve(ref(K.PROCESS, "Acme", "0.20mm Standard @Acme")).values
    assert v["layer_height"] == 0.2 and isinstance(v["layer_height"], float)
    assert v["wall_loops"] == 2 and isinstance(v["wall_loops"], int)
    assert v["line_width"] == "110%"  # percentages stay strings
    m = lib.resolve(ref(K.MACHINE, "Acme", "Acme One 0.4 nozzle")).values
    assert m["nozzle_diameter"] == [0.4]
    assert m["printable_area"][1] == "200x0"  # "200x0" is not a number
    assert m["default_bed_type"] == 4


def test_abstract_bases_and_model_stubs_are_hidden_from_search(lib):
    names = {r.name for r in lib.search(K.MACHINE, "", limit=50)}
    assert "fdm_base" not in names and "Acme One" not in names
    assert "Acme One 0.4 nozzle" in names
    assert lib.count(K.MACHINE) == len(names)


def test_search_is_accent_and_case_insensitive_including_turkish_i(lib):
    for q in (
        "celik sablon",
        "ÇELİK ŞABLON",
        "çelik şablon istanbul",
        "istanbul",
        "İSTANBUL",
        "ISTANBUL",
        "celik istanbul",
    ):
        assert [r.name for r in lib.search(K.MACHINE, q)] == ["Çelik Şablon İstanbul"], q


def test_search_matches_vendor_model_and_nozzle_and_filters_by_vendor(lib):
    assert {r.name for r in lib.search(K.MACHINE, "acme 0.8")} == {"Acme One 0.8 nozzle"}
    assert {r.name for r in lib.search(K.MACHINE, "0.8mm")} == {"Acme One 0.8 nozzle"}
    assert [r.name for r in lib.search(K.MACHINE, "acme", vendor="other")] == ["Other Acme-like"]
    assert lib.search(K.MACHINE, "zzz") == ()
    assert lib.search(K.MACHINE, "acme", limit=0) == ()


def test_search_ranks_exact_then_prefix_then_shorter(lib):
    ranked = [r.name for r in lib.search(K.MACHINE, "acme")]
    prefix = [n for n in ranked if n.startswith("Acme")]
    assert ranked[: len(prefix)] == prefix  # names starting with the query first
    assert prefix == sorted(prefix, key=len)  # then less specific (shorter) first
    # a name that merely contains the word comes after prefix matches; a vendor-only match last
    assert ranked.index("Other Acme-like") > ranked.index("Acme One Pro 0.4 nozzle")
    assert ranked[-1] == "Çelik Şablon İstanbul"
    exact = lib.search(K.MACHINE, "acme one 0.4 nozzle")
    assert exact[0].name == "Acme One 0.4 nozzle"


def test_compatibility_list_condition_and_unknown(lib):
    m4 = ref(K.MACHINE, "Acme", "Acme One 0.4 nozzle")
    m8 = ref(K.MACHINE, "Acme", "Acme One 0.8 nozzle")
    proc = ref(K.PROCESS, "Acme", "0.20mm Standard @Acme")
    fil = ref(K.FILAMENT, "Acme", "Acme PLA")
    assert lib.compatibility(m4, fil, proc) is Compatibility.YES
    assert lib.compatibility(m8, fil, proc) is Compatibility.NO  # list says 0.4 only; condition too
    # a variable the machine does not define: unknown, never a guess
    lib.save_user_profile(
        K.PROCESS, "cond", {"compatible_printers_condition": "mystery==1"}, inherits=proc
    )
    uref = ref(K.PROCESS, "user", "cond")
    assert (
        lib.compatibility(m4, ref(K.FILAMENT, "OrcaFilamentLibrary", "Generic PLA"), uref)
        is Compatibility.UNKNOWN
    )


def test_limits_come_from_resolved_profiles(lib):
    lim = lib.limits(
        ref(K.MACHINE, "Acme", "Acme One 0.4 nozzle"),
        ref(K.PROCESS, "Acme", "0.20mm Standard @Acme"),
    )
    assert lim.build_volume_mm == (200.0, 180.0, 210.0)
    assert lim.nozzle_diameter_mm == 0.4
    assert lim.line_width_mm == pytest.approx(0.44)  # "110%" of the nozzle
    assert lim.layer_height_mm == 0.2
    assert lim.bed_type == "Textured PEI Plate"  # default_bed_type "4"


def test_user_profile_inherits_system_profile_without_touching_it(lib, tmp_path):
    sys_file = tmp_path / "sys" / "Acme" / "process" / "0.20mm Standard @Acme.json"
    before = hashlib.sha256(sys_file.read_bytes()).hexdigest()
    base = ref(K.PROCESS, "Acme", "0.20mm Standard @Acme")
    uref = lib.save_user_profile(
        K.PROCESS, "My calibrated", {"layer_height": "0.16"}, inherits=base
    )
    assert uref.vendor == "user"
    r = lib.resolve(uref)
    assert r.values["layer_height"] == 0.16  # user value wins
    assert r.values["wall_loops"] == 2  # inherited from the system chain
    assert r.chain[-1] == "My calibrated" and "0.20mm Standard @Acme" in r.chain
    assert lib.resolve(base).values["layer_height"] == 0.2  # system profile unchanged
    assert hashlib.sha256(sys_file.read_bytes()).hexdigest() == before
    assert uref in lib.search(K.PROCESS, "calibrated")
    lib.delete_user_profile(uref)
    assert lib.search(K.PROCESS, "calibrated") == ()


def test_user_profile_names_and_parents_are_validated(lib):
    for bad in ("../evil", "", ".hidden", "a/b"):
        with pytest.raises(ProfileError):
            lib.save_user_profile(K.PROCESS, bad, {})
    with pytest.raises(ProfileError):
        lib.save_user_profile(K.PROCESS, "x", {}, inherits=ref(K.PROCESS, "Acme", "no such"))


def test_index_is_cached_on_disk_and_reused(lib, tmp_path):
    lib.search(K.MACHINE, "acme")
    fresh = ProfileLibrary(tmp_path / "sys", "vTest")
    assert (tmp_path / "sys" / ".cadai-index-v1.json").exists()
    assert [r.name for r in fresh.search(K.MACHINE, "celik")] == ["Çelik Şablon İstanbul"]


def test_compatible_profiles_marks_unknown_and_drops_no(lib):
    m4 = ref(K.MACHINE, "Acme", "Acme One 0.4 nozzle")
    m8 = ref(K.MACHINE, "Acme", "Acme One 0.8 nozzle")
    proc = ref(K.PROCESS, "Acme", "0.20mm Standard @Acme")
    lib.save_user_profile(
        K.FILAMENT, "mystery", {"compatible_printers_condition": "mystery==1"}, inherits=None
    )
    names4 = {r.name: c for r, c in lib.compatible_profiles(m4, K.FILAMENT, "", 20)}
    assert names4["Acme PLA"] is Compatibility.YES
    assert names4["mystery"] is Compatibility.UNKNOWN
    # proven fits come before the undecided ones
    order = [c for _, c in lib.compatible_profiles(m4, K.FILAMENT, "", 20)]
    assert order == sorted(order, key=lambda c: c is Compatibility.UNKNOWN)
    # 0.8 nozzle: the list on "Acme PLA" and the process condition both say no
    assert "Acme PLA" not in {r.name for r, _ in lib.compatible_profiles(m8, K.FILAMENT, "", 20)}
    assert lib.compatible_profiles(m8, K.PROCESS, "", 20) == ()
    # a filament is also tested against the chosen process
    assert lib.compatible_profiles(m4, K.PROCESS, "", 20)[0][0] == proc
