"""Which bed plate to print on, decided from evidence (never a silent default).

The slicer takes the plate's temperature from the filament profile's ``<plate>_temp`` key. A key
the chain does not define at all falls back to the slicer's own default (45 C), which is how a
PETG print once got a 45 C bed. So the choice is read from the profile chain:

1. the machine's ``default_bed_type``, when it has one;
2. else the plates the FILAMENT chain itself defines, most specific level first: the vendor's
   profile (and its ``@base``), then the type-level base (``fdm_filament_pet``); the root
   ``fdm_filament_common`` holds one default for every material and counts for nothing. A
   plate with temperature 0 is one the filament does not support. Exactly one plate at the
   first level that defines any: that plate, with the reason;
3. several, or none: NO choice. The user is asked, each option with its temperature.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .profiles import BED_TEMP_KEYS, BED_TYPE_BY_INDEX, ChainLink, ProfileLibrary

LEVEL_PROFILE = "profile"
LEVEL_TYPE = "type"
LEVEL_GENERIC = "generic"


@dataclass(frozen=True)
class PlateOption:
    plate: str
    temp_c: float | None
    initial_layer_c: float | None
    #: Where the temperature comes from: the profile that defines it and its level, or
    #: ``undefined`` (no profile of the chain defines it: the slicer's own default applies).
    source: str
    level: str | None


@dataclass(frozen=True)
class BedChoice:
    #: The plate, or None when the user has to pick.
    bed_type: str | None
    reason: str
    options: tuple[PlateOption, ...]


def _num(v: Any) -> float | None:
    if isinstance(v, list):
        v = v[0] if v else None
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def _levels(links: tuple[ChainLink, ...]) -> list[tuple[ChainLink, str]]:
    out = []
    for i, link in enumerate(links):
        if i == 0 and not link.instantiable:
            level = LEVEL_GENERIC
        elif not link.instantiable and link.name.startswith("fdm_"):
            level = LEVEL_TYPE
        else:
            level = LEVEL_PROFILE
        out.append((link, level))
    return out


def plate_options(library: ProfileLibrary, filament: Any) -> tuple[PlateOption, ...]:
    """Every plate with its effective temperature and where that temperature is defined."""
    links = _levels(library.chain_links(filament))
    out = []
    for plate, key in BED_TEMP_KEYS.items():
        source, level, found = "undefined", None, False
        first_defined = False
        for link, lvl in links:  # later (more specific) links win
            if key in link.values:
                source, level, found = link.name, lvl, True
            if key + "_initial_layer" in link.values and lvl != LEVEL_GENERIC:
                first_defined = True
        resolved = library.resolve(filament).values
        out.append(
            PlateOption(
                plate=plate,
                temp_c=_num(resolved.get(key)) if found else None,
                initial_layer_c=(
                    _num(resolved.get(key + "_initial_layer")) if found and first_defined else None
                ),
                source=source,
                level=level,
            )
        )
    return tuple(out)


def machine_default(library: ProfileLibrary, machine: Any) -> str | None:
    v = library.resolve(machine).values.get("default_bed_type")
    if isinstance(v, str) and v in BED_TEMP_KEYS:
        return v
    if isinstance(v, int) and not isinstance(v, bool) and v in BED_TYPE_BY_INDEX:
        return BED_TYPE_BY_INDEX[v]
    return None


def choose(library: ProfileLibrary, machine: Any, filament: Any) -> BedChoice:
    options = plate_options(library, filament)
    usable = tuple(o for o in options if o.level is not None and (o.temp_c or 0) > 0)
    default = machine_default(library, machine)
    if default is not None:
        return BedChoice(default, f"tabla tipi: {default} — yazıcı profilinin varsayılanı", options)
    for level, label in ((LEVEL_PROFILE, "filament profili"), (LEVEL_TYPE, "malzeme türü tabanı")):
        at = [o for o in usable if o.level == level]
        if len(at) == 1:
            o = at[0]
            return BedChoice(
                o.plate,
                f"tabla tipi: {o.plate} — {label} yalnızca bu tip için sıcaklık tanımlıyor "
                f"({o.source})",
                options,
            )
        if len(at) > 1:
            names = ", ".join(o.plate for o in at)
            return BedChoice(None, f"{label} birden çok tabla tipi tanımlıyor: {names}", options)
    return BedChoice(None, "filament profili hiçbir tabla tipi için sıcaklık tanımlamıyor", options)


def candidates(choice: BedChoice) -> tuple[PlateOption, ...]:
    """The plates to offer the user: those the filament defines a usable temperature for; when
    it defines none, every plate (each shown with the temperature the slicer would use)."""
    defined = tuple(o for o in choice.options if o.level is not None and (o.temp_c or 0) > 0)
    return defined or choice.options


def effective(library: ProfileLibrary, filament: Any, plate: str) -> PlateOption:
    return next(o for o in plate_options(library, filament) if o.plate == plate)


# --------------------------------------------------------------------------- temperatures


@dataclass(frozen=True)
class Warn:
    id: str
    message: str
    hint: str


@dataclass(frozen=True)
class Temperatures:
    """What the G-code will command for this filament on this plate, and what is odd about it."""

    nozzle_c: float | None
    nozzle_initial_c: float | None
    plate: str | None
    #: None: no plate chosen yet, or the filament chain defines no temperature for it.
    bed_c: float | None
    bed_initial_c: float | None
    plate_source: str | None
    plate_level: str | None
    filament_type: str | None
    material: str | None
    warnings: tuple[Warn, ...]


def _fmt(v: float) -> str:
    return f"{v:g}"


def temperatures(library: ProfileLibrary, filament: Any, plate: str | None) -> Temperatures:
    import cadai_core.slicer.materials as materials  # noqa: PLR0402  (the module, not the package __init__: no import cycle)

    values = library.resolve(filament).values
    nozzle = _num(values.get("nozzle_temperature"))
    nozzle0 = _num(values.get("nozzle_temperature_initial_layer"))
    ftype = values.get("filament_type")
    ftype = ftype[0] if isinstance(ftype, list) and ftype else ftype
    opts = plate_options(library, filament)
    opt = next((o for o in opts if o.plate == plate), None)
    bed = opt.temp_c if opt else None
    bed0 = opt.initial_layer_c if opt else None
    warns: list[Warn] = []
    if plate and opt is not None and opt.level is None:
        warns.append(
            Warn(
                "bed_undefined",
                f"Seçili tabla tipi ({plate}) için filament profili sıcaklık tanımlamıyor; "
                "dilimleyicinin genel varsayılan tabla sıcaklığı kullanılır.",
                "Sıcaklığı tanımlı bir tabla tipi seçin: "
                + (
                    ", ".join(
                        f"{o.plate} ({_fmt(o.temp_c or 0)} °C)"
                        for o in opts
                        if o.level and (o.temp_c or 0) > 0
                    )
                    or "yok"
                )
                + ".",
            )
        )
    plaus = materials.check(ftype if isinstance(ftype, str) else None, bed, nozzle)
    if plaus.material and plaus.bed_ok is False and bed is not None and plaus.bed_range:
        lo, hi = plaus.bed_range
        fits = [
            f"{o.plate} ({_fmt(o.temp_c or 0)} °C)"
            for o in opts
            if o.level and o.temp_c is not None and lo <= o.temp_c <= hi
        ]
        warns.append(
            Warn(
                "bed_range",
                f"Tabla {_fmt(bed)} °C; {plaus.material} için alışılmış aralık "
                f"{_fmt(lo)}–{_fmt(hi)} °C. Tabla tipi yanlış seçilmiş olabilir.",
                "Aralıktaki tabla tipleri: " + ", ".join(fits) + "."
                if fits
                else "Aralıkta tanımlı tabla tipi yok: filament profilini gözden geçirin.",
            )
        )
    if plaus.material and plaus.nozzle_ok is False and nozzle is not None and plaus.nozzle_range:
        lo, hi = plaus.nozzle_range
        warns.append(
            Warn(
                "nozzle_range",
                f"Nozül {_fmt(nozzle)} °C; {plaus.material} için alışılmış aralık "
                f"{_fmt(lo)}–{_fmt(hi)} °C. Filament profili yanlış seçilmiş olabilir.",
                "Malzemeye uygun bir filament profili seçin (project printers kind=filament).",
            )
        )
    return Temperatures(
        nozzle,
        nozzle0,
        plate,
        bed,
        bed0,
        opt.source if opt else None,
        opt.level if opt else None,
        ftype if isinstance(ftype, str) else None,
        plaus.material,
        tuple(warns),
    )
