"""Usual temperature ranges of common filament types: a plausibility check, not a rule.

A value outside its range does not mean the print fails; it means a person should look. The
ranges are data with their source. A type that is not in the table is "not checked", never
"fine". Sources: ``docs/research/05-basilabilirlik.md`` (ABS/ASA bed 80-110 C, line 122) and the
stock OrcaSlicer filament profiles of Prusa, Bambu Lab and Creality (PLA 35-70 C: a cool plate
runs PLA at 35 C, a hot plate at 55-65 C; PETG 70-90 C hot plate; nozzle ranges from the same
profiles and the manufacturers' data sheets). Approximate on purpose: the lower and upper limits
are widened to the stock profiles' own spread.
"""

from __future__ import annotations

from dataclasses import dataclass

SOURCE = "docs/research/05-basilabilirlik.md ve üretici profilleri (yaklaşık)"


@dataclass(frozen=True)
class Range:
    bed: tuple[float, float]
    nozzle: tuple[float, float]


RANGES: dict[str, Range] = {
    "PLA": Range(bed=(30.0, 70.0), nozzle=(190.0, 240.0)),
    "PETG": Range(bed=(70.0, 90.0), nozzle=(220.0, 260.0)),
    "ABS": Range(bed=(80.0, 110.0), nozzle=(230.0, 270.0)),
    "ASA": Range(bed=(80.0, 110.0), nozzle=(230.0, 270.0)),
}
_ALIASES = {"PET": "PETG", "PCTG": "PETG"}


def material_class(filament_type: str | None) -> str | None:
    """``"PETG-CF"`` -> ``"PETG"``; None for a type the table does not know."""
    if not filament_type:
        return None
    base = str(filament_type).upper().replace("+", "-").split("-")[0].split(" ")[0]
    base = _ALIASES.get(base, base)
    return base if base in RANGES else None


@dataclass(frozen=True)
class Plausibility:
    material: str | None  # the class that was compared with, None: not checked
    bed_ok: bool | None  # None: not checked
    nozzle_ok: bool | None
    bed_range: tuple[float, float] | None
    nozzle_range: tuple[float, float] | None


def check(filament_type: str | None, bed_c: float | None, nozzle_c: float | None) -> Plausibility:
    cls = material_class(filament_type)
    if cls is None:
        return Plausibility(None, None, None, None, None)
    r = RANGES[cls]
    return Plausibility(
        cls,
        None if bed_c is None else r.bed[0] <= bed_c <= r.bed[1],
        None if nozzle_c is None else r.nozzle[0] <= nozzle_c <= r.nozzle[1],
        r.bed,
        r.nozzle,
    )
