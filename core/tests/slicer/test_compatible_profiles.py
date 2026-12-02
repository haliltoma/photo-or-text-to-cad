"""``compatible_profiles``: the filament and process profiles that fit one machine."""

from __future__ import annotations

import pytest

from cadai_core.backends.api import ProfileKind as K
from cadai_core.backends.api import ProfileRef
from cadai_core.slicer.profiles import Compatibility, ProfileLibrary

pytestmark = pytest.mark.slow


def machine(library: ProfileLibrary, query: str) -> ProfileRef:
    return library.search(K.MACHINE, query, limit=1)[0]


@pytest.mark.parametrize(
    ("query", "vendor", "marker"),
    [
        ("Prusa MK4S 0.4", "Prusa", "MK4S"),
        ("Creality K2 Pro 0.4", "Creality", "K2 Pro"),
        ("Bambu Lab A1 0.4", "BBL", "A1"),
    ],
)
def test_pla_and_a_layer_profile_are_found_for_machines_of_different_vendors(
    library: ProfileLibrary, query: str, vendor: str, marker: str
) -> None:
    m = machine(library, query)
    filaments = library.compatible_profiles(m, K.FILAMENT, "PLA", 5)
    processes = library.compatible_profiles(m, K.PROCESS, "0.20", 5)
    assert filaments and processes
    assert all(p.kind is K.FILAMENT and c is Compatibility.YES for p, c in filaments)
    assert any(marker in p.name for p, _ in processes)
    # the machine's own bundle and the shared library only: no third-party vendor's profile
    assert {p.vendor for p, _ in filaments + processes} <= {vendor, "OrcaFilamentLibrary"}
    # every answer really slices together with the machine
    for f, _ in filaments:
        assert library.compatibility(m, f, processes[0][0]) is not Compatibility.NO


def test_incompatible_profiles_are_left_out(library: ProfileLibrary) -> None:
    m = machine(library, "Bambu Lab A1 0.4")
    names = {p.name for p, _ in library.compatible_profiles(m, K.PROCESS, "", 500)}
    assert "0.20mm Standard @BBL A1" in names
    assert not any("@BBL X1C" in n for n in names)  # another printer's process profile


def test_the_machine_kind_is_refused_and_limit_zero_is_empty(library: ProfileLibrary) -> None:
    m = machine(library, "Prusa MK4S 0.4")
    with pytest.raises(ValueError):
        library.compatible_profiles(m, K.MACHINE)
    assert library.compatible_profiles(m, K.FILAMENT, "PLA", 0) == ()


def test_the_backend_exposes_it(backend) -> None:
    m = backend.search_profiles(K.MACHINE, "Prusa MK4S 0.4", limit=1)[0]
    found = backend.compatible_profiles(m, K.PROCESS, "0.20", 3)
    assert found and all(isinstance(c, Compatibility) for _, c in found)
