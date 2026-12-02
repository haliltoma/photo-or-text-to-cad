"""Compare what the G-code says the slicer used with what the profiles (plus overrides) say it
must have used. Exit code 0 proves nothing; this is the check that does.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from cadai_core.backends.api import SettingMismatch, SliceRequest

from .gcode import GcodeFacts, config_value, split_values, to_number
from .profiles import BED_TEMP_KEYS, ProfileLibrary


@dataclass(frozen=True)
class Check:
    key: str
    source: str  # "machine" | "filament" | "process"
    kind: str  # "num" | "str" | "bool" | "area" | "length" (mm or % of nozzle)


#: Keys compared between the resolved profiles and the G-code's CONFIG block. Data, extend
#: freely. Bed-plate temperatures are added per request (they depend on the plate).
CHECKS: tuple[Check, ...] = (
    Check("nozzle_temperature", "filament", "num"),
    Check("nozzle_temperature_initial_layer", "filament", "num"),
    Check("layer_height", "process", "num"),
    Check("initial_layer_print_height", "process", "num"),
    Check("line_width", "process", "length"),
    Check("outer_wall_line_width", "process", "length"),
    Check("inner_wall_line_width", "process", "length"),
    Check("initial_layer_line_width", "process", "length"),
    Check("sparse_infill_line_width", "process", "length"),
    Check("filament_max_volumetric_speed", "filament", "num"),
    Check("wall_loops", "process", "num"),
    Check("sparse_infill_density", "process", "num"),
    Check("sparse_infill_pattern", "process", "str"),
    Check("enable_support", "process", "bool"),
    Check("support_type", "process", "str"),
    Check("brim_type", "process", "str"),
    Check("brim_width", "process", "num"),
    Check("top_shell_layers", "process", "num"),
    Check("bottom_shell_layers", "process", "num"),
    Check("outer_wall_speed", "process", "num"),
    Check("inner_wall_speed", "process", "num"),
    Check("sparse_infill_speed", "process", "num"),
    Check("nozzle_diameter", "machine", "num"),
    Check("filament_diameter", "filament", "num"),
    Check("printable_area", "machine", "area"),
    Check("printable_height", "machine", "num"),
)
_TOL = 1e-6


def _first(v: Any) -> Any:
    return v[0] if isinstance(v, list) and v else v


def expected_settings(
    request: SliceRequest, library: ProfileLibrary, patch: Mapping[str, str]
) -> tuple[dict[str, Any], dict[str, Check], float]:
    """(key -> expected value, key -> check, nozzle diameter) from the resolved profiles with
    ``patch`` (the validated overrides, already in config form) applied to the process."""
    resolved = {
        "machine": library.resolve(request.machine).values,
        "filament": library.resolve(request.filament).values,
        "process": {**library.resolve(request.process).values, **patch},
    }
    checks = list(CHECKS)
    plate = BED_TEMP_KEYS.get(request.bed_type)
    if plate:
        checks += [
            Check(plate, "filament", "num"),
            Check(plate + "_initial_layer", "filament", "num"),
        ]
    expected: dict[str, Any] = {}
    used: dict[str, Check] = {}
    for c in checks:
        if c.key in resolved[c.source]:
            expected[c.key] = resolved[c.source][c.key]
            used[c.key] = c
    expected["curr_bed_type"] = request.bed_type
    used["curr_bed_type"] = Check("curr_bed_type", "request", "str")
    nozzle = float(_first(resolved["machine"].get("nozzle_diameter", 0.4)) or 0.4)
    return expected, used, nozzle


def _clean(v: Any) -> Any:
    return str(v).strip().strip('"')


def _num(v: Any) -> float | None:
    v = _first(v)
    if isinstance(v, bool):
        return float(v)
    if isinstance(v, int | float):
        return float(v)
    if isinstance(v, str):
        try:
            return float(split_values(v)[0].rstrip("%")) if split_values(v) else None
        except ValueError:
            return None
    return None


def _mm(v: Any, nozzle: float) -> float | None:
    v = _first(v)
    if isinstance(v, str) and v.strip().endswith("%"):
        n = _num(v)
        return None if n is None else nozzle * n / 100.0
    return _num(v)


def _same(a: float | None, b: float | None, tol: float = _TOL) -> bool:
    return a is not None and b is not None and math.isclose(a, b, rel_tol=1e-9, abs_tol=tol)


def compare(
    expected: Mapping[str, Any], used: Mapping[str, Check], nozzle: float, facts: GcodeFacts
) -> list[SettingMismatch]:
    cfg = facts.config
    out: list[SettingMismatch] = []
    for key, want in expected.items():
        chk = used[key]
        raw = cfg.get(key)
        if raw is None:
            out.append(SettingMismatch(key=key, expected=_show(want), actual=None))
            continue
        if chk.kind == "num" or chk.kind == "bool":
            ok = _same(_num(want), to_number(raw))
        elif chk.kind == "length":
            ok = _same(
                _mm(want, nozzle), _mm(split_values(raw)[0] if "%" not in raw else raw, nozzle)
            )
        elif chk.kind == "area":
            ok = [_clean(p) for p in _listify(want)] == [_clean(p) for p in raw.split(",")]
        else:
            ok = _clean(_first(want)) == _clean(split_values(raw)[0] if split_values(raw) else raw)
        if not ok:
            out.append(
                SettingMismatch(
                    key=key,
                    expected=_show(want),
                    actual=config_value(cfg, key) if chk.kind != "area" else raw,
                )
            )
    out += _body_checks(expected, facts)
    return out


def _listify(v: Any) -> list[Any]:
    return v if isinstance(v, list) else [v]


def _show(v: Any) -> Any:
    v = _first(v) if isinstance(v, list) and len(v) == 1 else v
    return v


def _body_checks(expected: Mapping[str, Any], facts: GcodeFacts) -> list[SettingMismatch]:
    """What the printer is really told to do, not just the settings echo."""
    out: list[SettingMismatch] = []

    def commanded(key: str, got: set[float], label: str) -> None:
        want = _num(expected.get(key))
        # Klipper-style start G-code passes temperatures to a macro and issues no M104/M109
        # itself: only judge when the file commands temperatures at all.
        if want is None or want <= 0 or not any(t > 0 for t in got):
            return
        if not any(_same(want, t) for t in got):
            out.append(SettingMismatch(key=label, expected=want, actual=sorted(got)))

    commanded(
        "nozzle_temperature_initial_layer",
        facts.nozzle_commanded,
        "gcode:nozzle_temperature_commanded",
    )
    plate = BED_TEMP_KEYS.get(str(expected.get("curr_bed_type")))
    if plate:
        commanded(plate + "_initial_layer", facts.bed_commanded, "gcode:bed_temperature_commanded")
    lh = _num(expected.get("layer_height"))
    first = _num(expected.get("initial_layer_print_height"))
    if facts.layer_heights and lh is not None and first is not None:
        if not _same(facts.layer_heights[0], first, 0.011):
            out.append(
                SettingMismatch(
                    key="gcode:first_layer_height",
                    expected=first,
                    actual=round(facts.layer_heights[0], 4),
                )
            )
        # Support-aware slicing shortens a few layers (to land exactly on a support interface),
        # so the rule is: none taller than the setting, and the usual one equals it.
        later = [round(h, 3) for h in facts.layer_heights[1:]]
        if later:
            usual = Counter(later).most_common(1)[0][0]
            if max(later) > lh + 0.011 or not _same(usual, lh, 0.011):
                out.append(
                    SettingMismatch(
                        key="gcode:layer_height",
                        expected=lh,
                        actual={"usual": usual, "max": max(later)},
                    )
                )
    limit = _num(expected.get("filament_max_volumetric_speed"))
    if limit and facts.max_flow_mm3_s and facts.max_flow_mm3_s > limit * 1.10:
        out.append(
            SettingMismatch(
                key="gcode:max_volumetric_speed_observed",
                expected=f"<= {limit:g}",
                actual=facts.max_flow_mm3_s,
            )
        )
    return out
