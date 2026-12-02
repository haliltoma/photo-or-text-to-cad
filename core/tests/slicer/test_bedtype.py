"""Which bed plate, from the filament profile's own evidence (real OrcaSlicer profiles).

The defect: a PETG setup with no plate named got "Textured PEI Plate"; the Prusa PETG profile
defines no temperature for it, the slicer fell back to its own default and the G-code heated
the bed to 45 C (M140 S45). These tests start from that exact setup."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from cadai_core.backends.api import ProfileKind as K
from cadai_core.backends.api import SliceRequest
from cadai_core.slicer import bedtype, materials, smoke

pytestmark = pytest.mark.slow

PRUSA_PETG = ("Prusa MK4S 0.4", "Prusament PETG @MK4S", "0.20mm STRUCTURAL @MK4S 0.4")


def pick(backend, machine_q: str, filament: str, process: str):
    m = backend.search_profiles(K.MACHINE, machine_q, limit=1)[0]
    f = next(
        r for r, _ in backend.compatible_profiles(m, K.FILAMENT, filament, 10) if r.name == filament
    )
    p = next(
        r for r, _ in backend.compatible_profiles(m, K.PROCESS, process, 10) if r.name == process
    )
    return m, f, p


def bed_commands(gcode: Path) -> set[float]:
    return {float(x) for x in re.findall(r"^M1[49]0 S(\d+)", gcode.read_text(), re.MULTILINE)} - {
        0.0
    }  # 0: shutdown


def test_prusa_petg_is_put_on_the_high_temp_plate_with_the_reason(backend) -> None:
    m, f, _ = pick(backend, *PRUSA_PETG[:2], PRUSA_PETG[2])
    choice = backend.choose_bed_type(m, f)
    assert choice.bed_type == "High Temp Plate"
    assert "yalnızca bu tip için sıcaklık tanımlıyor" in choice.reason
    hot = backend.plate_option(f, "High Temp Plate")
    assert (hot.temp_c, hot.initial_layer_c, hot.level) == (90.0, 85.0, "profile")
    textured = backend.plate_option(f, "Textured PEI Plate")
    assert textured.level is None and textured.temp_c is None  # defined nowhere in the chain
    assert textured.source == "undefined"


def test_the_old_choice_really_produced_a_45_degree_bed_and_is_now_flagged(
    backend, tmp_path, cube_stl
) -> None:
    """Reproduces the defect: slicing with the plate the old code picked heats the bed to 45."""
    m, f, p = pick(backend, *PRUSA_PETG)
    req = SliceRequest(
        model=str(cube_stl), machine=m, filament=f, process=p, bed_type="Textured PEI Plate"
    )
    res = backend.slice(req, tmp_path / "old")
    assert res.ok and backend.verify(req, res) == ()  # "profillerle birebir uyumlu": and wrong
    assert bed_commands(Path(res.gcode)) == {45.0}
    # the temperatures say it before slicing ...
    t = backend.temperatures(f, "Textured PEI Plate")
    assert [w.id for w in t.warnings] == ["bed_undefined"]
    assert "High Temp Plate (90 °C)" in t.warnings[0].hint
    # ... and the smoke checks (the same ones every installed version passes) catch the file
    keys = [m_.key for m_ in smoke._smoke_checks(Path(res.gcode))]
    assert "smoke:bed_temperature_plausible" in keys


def test_the_chosen_plate_heats_the_bed_for_petg(backend, tmp_path, cube_stl) -> None:
    m, f, p = pick(backend, *PRUSA_PETG)
    plate = backend.choose_bed_type(m, f).bed_type
    req = SliceRequest(model=str(cube_stl), machine=m, filament=f, process=p, bed_type=plate)
    res = backend.slice(req, tmp_path / "new")
    assert res.ok and backend.verify(req, res) == ()
    assert bed_commands(Path(res.gcode)) == {90.0, 85.0}
    assert "smoke:bed_temperature_plausible" not in [
        x.key for x in smoke._smoke_checks(Path(res.gcode))
    ]
    t = backend.temperatures(f, plate)
    assert (t.nozzle_c, t.bed_c, t.bed_initial_c, t.material, t.warnings) == (
        240.0,
        90.0,
        85.0,
        "PETG",
        (),
    )


def test_an_ambiguous_profile_is_not_decided_but_listed_with_temperatures(backend) -> None:
    m, f, _ = pick(backend, "Prusa MK4S 0.4", "Prusament PLA @MK4S", "0.20mm SPEED @MK4S 0.4")
    choice = backend.choose_bed_type(m, f)
    assert choice.bed_type is None and "birden çok" in choice.reason
    shown = {o.plate: o.temp_c for o in bedtype.candidates(choice)}
    assert shown == {"Cool Plate": 35.0, "High Temp Plate": 60.0}  # 0 = not supported: left out


def test_a_machine_default_wins(backend, monkeypatch) -> None:
    m, f, _ = pick(backend, *PRUSA_PETG)
    monkeypatch.setattr(bedtype, "machine_default", lambda lib, mach: "Cool Plate")
    assert backend.choose_bed_type(m, f).bed_type == "Cool Plate"


def test_the_materials_table_knows_what_it_knows() -> None:
    assert materials.material_class("PETG-CF") == "PETG"
    assert materials.material_class("PLA+") == "PLA" and materials.material_class("TPU") is None
    assert materials.check("PETG", 45, 240).bed_ok is False
    assert materials.check("PETG", 85, 240).bed_ok is True
    unknown = materials.check("PA", 90, 280)
    assert (unknown.material, unknown.bed_ok, unknown.nozzle_ok) == (None, None, None)


MATRIX = [
    ("prusa", "Prusa MK4S 0.4", "PLA", "Prusament PLA @MK4S", "0.20mm SPEED @MK4S 0.4"),
    ("prusa", "Prusa MK4S 0.4", "PETG", "Prusament PETG @MK4S", "0.20mm STRUCTURAL @MK4S 0.4"),
    (
        "creality",
        "Creality K2 Pro 0.4",
        "PLA",
        "Generic PLA @K2 Pro-all",
        "0.20mm Standard @Creality K2 Pro 0.4 nozzle",
    ),
    (
        "creality",
        "Creality K2 Pro 0.4",
        "PETG",
        "Generic PETG @K2 Pro-all",
        "0.20mm Standard @Creality K2 Pro 0.4 nozzle",
    ),
    ("bambu", "Bambu Lab A1 0.4", "PLA", "Generic PLA @BBL A1", "0.20mm Standard @BBL A1"),
    ("bambu", "Bambu Lab A1 0.4", "PETG", "Generic PETG @BBL A1", "0.20mm Standard @BBL A1"),
    ("voron", "Voron 2.4 350 0.4", "PLA", "Generic PLA @System", "0.20mm Standard @Voron"),
    ("voron", "Voron 2.4 350 0.4", "PETG", "Generic PETG @System", "0.20mm Standard @Voron"),
]


def test_the_same_trap_in_other_vendors_is_caught_or_asked(backend, tmp_path, cube_stl) -> None:
    """Vendor x material table: what the line would choose (or ask) and what the file commands
    for EVERY plate the old code could have picked. Prints the table (pytest -s)."""
    rows = []
    for vendor, machine_q, mat, filament, process in MATRIX:
        m = backend.search_profiles(K.MACHINE, machine_q, limit=1)[0]
        f = next(
            (
                r
                for r, _ in backend.compatible_profiles(m, K.FILAMENT, filament, 20)
                if r.name == filament
            ),
            None,
        )
        p = next(
            (
                r
                for r, _ in backend.compatible_profiles(m, K.PROCESS, process.split(" @")[0], 40)
                if r.name.startswith(process.split(" @")[0])
                and "Voron" in r.name
                or r.name == process
            ),
            None,
        )
        if f is None or p is None:
            rows.append((vendor, mat, "(profile not found)", "", ""))
            continue
        choice = backend.choose_bed_type(m, f)
        old = backend.temperatures(f, bedtype_old(backend, m, p))
        if choice.bed_type:
            plate = choice.bed_type
            req = SliceRequest(
                model=str(cube_stl), machine=m, filament=f, process=p, bed_type=plate
            )
            res = backend.slice(req, tmp_path / f"{vendor}{mat}")
            assert res.ok, res.error
            commanded = sorted(bed_commands(Path(res.gcode)))
            t = backend.temperatures(f, plate)
            assert not t.warnings, (vendor, mat, t.warnings)
            rows.append((vendor, mat, plate, commanded, backend.plate_option(f, plate).source))
        else:
            offered = bedtype.candidates(choice)
            assert offered, (vendor, mat)
            seen = []
            for o in offered:  # what the card promises is what the file commands
                req = SliceRequest(
                    model=str(cube_stl), machine=m, filament=f, process=p, bed_type=o.plate
                )
                res = backend.slice(req, tmp_path / f"{vendor}{mat}{o.plate}")
                assert res.ok, res.error
                commanded = bed_commands(Path(res.gcode))
                # a machine's start G-code may heat once, with the main temperature; never anything else
                assert o.temp_c in commanded and commanded <= {o.temp_c, o.initial_layer_c}, (
                    vendor,
                    mat,
                    o,
                )
                seen.append(f"{o.plate} {o.temp_c:g}")
            rows.append(
                (vendor, mat, "ASK: " + "; ".join(seen), "all verified", choice.reason[:40])
            )
        # the plate the OLD code picked (the printer's fallback) is flagged whenever it is odd
        if old.plate and old.warnings:
            rows.append((vendor, mat, f"old pick {old.plate}", [w.id for w in old.warnings], ""))
    print("\n[bed plate matrix: vendor | material | plate | commanded | source]")
    for r in rows:
        print("  ", " | ".join(str(x) for x in r))
    assert any(
        str(r[2]).startswith("High Temp") for r in rows if r[0] == "prusa" and r[1] == "PETG"
    )
    assert any(str(r[2]).startswith("ASK") for r in rows)


def bedtype_old(backend, machine, process) -> str:
    """What the old code returned: the machine default or the fallback plate."""
    return backend.limits(machine, process).bed_type
