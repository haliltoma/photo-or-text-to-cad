"""Independent resolver for the OrcaSlicer profile `inherits` chain.

This is the reference the smoke test compares the slicer against, so it must not depend on
the slicer. Semantics (OrcaSlicer wiki, "how to create profiles"): a profile gets every key of
its parent (recursively); keys present in the child replace the parent's value as a whole
(no list merging). Only the `inherits` field creates inheritance.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

MAX_DEPTH = 16
# Bookkeeping keys that are not print settings.
META_KEYS = {"inherits", "include", "from", "instantiation", "setting_id", "name", "version", "type",
             "is_custom_defined", "description", "filament_id", "compatible_printers",
             "compatible_printers_condition", "compatible_prints", "compatible_prints_condition"}


class InheritError(ValueError):
    pass


@dataclass(frozen=True)
class Resolved:
    values: dict          # fully merged, leaf wins
    chain: list[str]      # leaf first, root last


def _as_list(v) -> list[str]:
    if v in (None, ""):
        return []
    return [v] if isinstance(v, str) else list(v)


def resolve(name: str, load: Callable[[str], dict]) -> Resolved:
    """`load(name)` returns the raw JSON dict of the profile with that exact `name`.

    Layering order, as the slicer's vendor loader does it (PresetBundle.cpp): the parent named in
    `inherits` (recursively), then each preset listed in `include` in order (each resolved the
    same way), then the profile's own keys on top. `chain` lists every profile that took part,
    leaf first."""
    chain: list[str] = []

    def walk(cur: str, stack: tuple[str, ...]) -> dict:
        if cur in stack:
            raise InheritError(f"inheritance cycle: {' -> '.join(stack + (cur,))}")
        if len(stack) >= MAX_DEPTH:
            raise InheritError(f"inheritance deeper than {MAX_DEPTH}: {stack}")
        try:
            raw = load(cur)
        except KeyError as e:
            raise InheritError(f"profile not found: {cur!r} (via {' -> '.join(stack) or 'root'})") from e
        if cur not in chain:
            chain.append(cur)
        merged: dict = {}
        for parent in _as_list(raw.get("inherits")):
            merged.update(walk(parent, stack + (cur,)))
        for inc in _as_list(raw.get("include")):
            merged.update(walk(inc, stack + (cur,)))
        merged.update(raw)
        return merged

    merged = walk(name, ())
    merged["name"] = name
    merged.pop("inherits", None)
    merged.pop("include", None)
    return Resolved(merged, chain)


def first(value):
    """Per-filament / per-extruder settings are lists; the smoke test uses the first entry."""
    return value[0] if isinstance(value, list) and value else value


def as_number(value) -> float:
    return float(str(first(value)).strip().rstrip("%"))


# curr_bed_type value -> the key holding that plate's bed temperature
BED_TEMP_KEY = {
    "Cool Plate": "cool_plate_temp",
    "Engineering Plate": "eng_plate_temp",
    "High Temp Plate": "hot_plate_temp",
    "Textured PEI Plate": "textured_plate_temp",
    "Textured Cool Plate": "textured_cool_plate_temp",
    "Supertack Plate": "supertack_plate_temp",
}
BED_TEMP_INITIAL_KEY = {k: v + "_initial_layer" for k, v in BED_TEMP_KEY.items()}


def expected_values(machine: dict, process: dict, filament: dict, bed_type: str) -> dict:
    """The values the smoke test demands from the G-code, derived only from resolved profiles."""
    return {
        "nozzle_temperature": as_number(filament["nozzle_temperature"]),
        "nozzle_temperature_initial_layer": as_number(filament["nozzle_temperature_initial_layer"]),
        "bed_temperature": as_number(filament[BED_TEMP_KEY[bed_type]]),
        "bed_temperature_initial_layer": as_number(filament[BED_TEMP_INITIAL_KEY[bed_type]]),
        "layer_height": as_number(process["layer_height"]),
        "initial_layer_print_height": as_number(process["initial_layer_print_height"]),
        "filament_max_volumetric_speed": as_number(filament["filament_max_volumetric_speed"]),
        "nozzle_diameter": as_number(machine["nozzle_diameter"]),
        "filament_diameter": as_number(filament["filament_diameter"]),
    }
