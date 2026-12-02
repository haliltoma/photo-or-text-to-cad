"""The stock profile set of OrcaSlicer 2.5.3 (git tag v2.5.3): real data, no mocks."""

from __future__ import annotations

import random
import statistics
import time

import pytest

from cadai_core.backends.api import ProfileKind as K
from cadai_core.backends.api import ProfileRef
from cadai_core.slicer.profiles import Compatibility, ProfileError, ProfileLibrary

pytestmark = pytest.mark.slow


def ref(kind, vendor, name):
    return ProfileRef(kind=kind, vendor=vendor, name=name)


def test_random_200_profiles_resolve_without_error(library: ProfileLibrary):
    entries = [e for e in library._load_index().values() if e.instantiation != "hidden"]
    assert len(entries) > 10_000
    rng = random.Random(20261202)
    bad = []
    for e in rng.sample(entries, 200):
        try:
            r = library.resolve(ref(K(e.kind), e.vendor, e.name))
            assert r.chain[-1] == e.name and r.values["name"] == e.name
            assert "inherits" not in r.values and "include" not in r.values
        except ProfileError as ex:  # collect, then fail with all of them
            bad.append((e.vendor, e.name, repr(ex)))
    assert not bad, bad[:5]


def test_every_profile_in_the_library_resolves(library: ProfileLibrary):
    """Stronger than the sample: all ~15k files (inherits, include and cross-vendor links)."""
    failures = []
    for e in library._load_index().values():
        try:
            library.resolve(ref(K(e.kind), e.vendor, e.name))
        except ProfileError as ex:
            failures.append((e.vendor, e.name, repr(ex)))
    assert not failures, failures[:5]


def test_catalogue_size(library: ProfileLibrary):
    assert library.count(K.MACHINE) > 1000 and library.count(K.PROCESS) > 3000
    assert library.count(K.FILAMENT) > 5000 and len(library.vendors()) > 60


def test_search_is_fast_and_finds_the_right_thing(library: ProfileLibrary):
    queries = [
        (K.MACHINE, "k2 pro 0.4"),
        (K.MACHINE, "MK4S"),
        (K.MACHINE, "voron 350 0.4"),
        (K.MACHINE, "bambu lab a1"),
        (K.FILAMENT, "generic pla"),
        (K.PROCESS, "0.20mm standard"),
        (K.MACHINE, "ender"),
        (K.FILAMENT, "petg creality"),
    ]
    library.search(K.MACHINE, "warm")  # index load is measured by the cold-start test below
    times = []
    for kind, q in queries * 5:
        t0 = time.perf_counter()
        hits = library.search(kind, q, limit=20)
        times.append(time.perf_counter() - t0)
        assert hits, q
    assert max(times) < 0.1, f"slowest search {max(times) * 1000:.0f} ms"
    print(f"search median {statistics.median(times) * 1000:.2f} ms, max {max(times) * 1000:.2f} ms")
    top = library.search(K.MACHINE, "creality k2 pro 0.4 nozzle")[0]
    assert (top.vendor, top.name) == ("Creality", "Creality K2 Pro 0.4 nozzle")
    assert library.search(K.MACHINE, "BAMBU lab A1 mini")[0].name.startswith("Bambu Lab A1 mini")
    assert all(
        r.vendor == "Prusa" for r in library.search(K.MACHINE, "", vendor="prusa", limit=500)
    )


def test_search_cold_start_with_cached_index_is_fast(library: ProfileLibrary):
    fresh = ProfileLibrary(library.root, library.tag)
    t0 = time.perf_counter()
    fresh.search(K.MACHINE, "k2 pro")
    assert time.perf_counter() - t0 < 1.0  # first call includes loading the on-disk index


@pytest.mark.parametrize(
    ("vendor", "machine", "volume", "nozzle"),
    [
        ("Creality", "Creality K2 Pro 0.4 nozzle", (300, 300, 300), 0.4),
        ("Prusa", "Prusa MK4S 0.4 nozzle", (250, 210, 220), 0.4),
        ("Prusa", "Prusa MK4S 0.6 nozzle", (250, 210, 220), 0.6),
        ("Voron", "Voron 2.4 350 0.4 nozzle", (350, 350, 325), 0.4),
        ("BBL", "Bambu Lab A1 0.4 nozzle", (256, 256, 256), 0.4),
    ],
)
def test_known_printers_have_their_published_build_volume_and_nozzle(
    library, vendor, machine, volume, nozzle
):
    m = ref(K.MACHINE, vendor, machine)
    default_process = library.resolve(m).values["default_print_profile"]
    lim = library.limits(m, ref(K.PROCESS, vendor, default_process))
    assert lim.build_volume_mm == tuple(float(v) for v in volume)
    assert lim.nozzle_diameter_mm == nozzle
    assert lim.layer_height_mm > 0 and 0 < lim.line_width_mm < 2 * nozzle
    assert lim.bed_type in {
        "Textured PEI Plate",
        "Cool Plate",
        "High Temp Plate",
        "Engineering Plate",
        "Textured Cool Plate",
        "Supertack Plate",
    }


def test_compatibility_on_real_expressions_and_lists(library: ProfileLibrary):
    mk4 = ref(K.MACHINE, "Prusa", "Prusa MK4S 0.4 nozzle")
    mk4_08 = ref(K.MACHINE, "Prusa", "Prusa MK4S 0.8 nozzle")
    pla = ref(K.FILAMENT, "Prusa", "Generic PLA @Prusa MK4S")  # compatible_printers list
    speed = ref(
        K.PROCESS, "Prusa", "0.20mm SPEED @MK4S 0.4"
    )  # printer_notes=~/.../ + nozzle[0]==0.4
    assert library.compatibility(mk4, pla, speed) is Compatibility.YES
    assert library.compatibility(mk4_08, pla, speed) is Compatibility.NO
    k2 = ref(K.MACHINE, "Creality", "Creality K2 Pro 0.4 nozzle")
    assert library.compatibility(k2, pla, speed) is Compatibility.NO  # other vendor's profiles
    k2_set = (
        ref(K.FILAMENT, "Creality", "Generic PLA @K2 Pro-all"),
        ref(K.PROCESS, "Creality", "0.20mm Standard @Creality K2 Pro 0.4 nozzle"),
    )
    assert library.compatibility(k2, *k2_set) is Compatibility.YES


def test_user_profile_on_real_system_profile(library: ProfileLibrary, tmp_path):
    lib = ProfileLibrary(library.root, library.tag, tmp_path / "user")
    base = ref(K.FILAMENT, "Creality", "Generic PLA @K2 Pro-all")
    before = lib.resolve(base).values["nozzle_temperature"]
    u = lib.save_user_profile(
        K.FILAMENT,
        "K2 PLA calibrated",
        {"nozzle_temperature": ["212"], "pressure_advance": ["0.045"]},
        inherits=base,
    )
    r = lib.resolve(u)
    assert r.values["nozzle_temperature"] == [212] and r.values["pressure_advance"] == [0.045]
    assert r.values["filament_type"] == lib.resolve(base).values["filament_type"]  # inherited
    assert lib.resolve(base).values["nozzle_temperature"] == before  # system profile unchanged
