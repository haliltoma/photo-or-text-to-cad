"""The closed set of process settings a caller may change (PRD K12).

Anything else is rejected with an explicit error: the printability station and the agent get a
small, validated action set, never free-form slicer flags. The list is data (``ALLOWED``);
value ranges that depend on the printer (layer heights) come from the resolved machine profile.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


class OverrideError(ValueError):
    """An override key is not allowed or its value is out of range."""


@dataclass(frozen=True)
class Spec:
    key: str
    kind: str  # "float" | "int" | "bool" | "enum" | "percent" | "scale"
    doc: str
    lo: float | None = None
    hi: float | None = None
    choices: tuple[str, ...] = ()
    #: ``float`` kinds only: bounds also come from the machine profile (min/max layer height).
    layer_height: bool = False


ALLOWED: dict[str, Spec] = {
    s.key: s
    for s in (
        Spec(
            "layer_height",
            "float",
            "layer height, mm (machine min/max layer height apply)",
            lo=0.04,
            hi=1.0,
            layer_height=True,
        ),
        Spec(
            "initial_layer_print_height",
            "float",
            "first layer height, mm",
            lo=0.04,
            hi=1.0,
            layer_height=True,
        ),
        Spec("wall_loops", "int", "number of perimeters", lo=1, hi=20),
        Spec("top_shell_layers", "int", "solid layers on top", lo=0, hi=50),
        Spec("bottom_shell_layers", "int", "solid layers on the bottom", lo=0, hi=50),
        Spec(
            "sparse_infill_density",
            "percent",
            "infill, 0-100 (a number is percent; '20%' also ok)",
            lo=0,
            hi=100,
        ),
        Spec(
            "sparse_infill_pattern",
            "enum",
            "infill pattern",
            choices=(
                "concentric",
                "zig-zag",
                "grid",
                "line",
                "cubic",
                "triangles",
                "tri-hexagon",
                "gyroid",
                "honeycomb",
                "adaptivecubic",
                "alignedrectilinear",
                "3dhoneycomb",
                "hilbertcurve",
                "archimedeanchords",
                "octagramspiral",
                "supportcubic",
                "lightning",
                "crosshatch",
                "rectilinear",
            ),
        ),
        Spec("enable_support", "bool", "supports on/off"),
        Spec(
            "support_type",
            "enum",
            "support kind",
            choices=("normal(auto)", "tree(auto)", "normal(manual)", "tree(manual)"),
        ),
        Spec(
            "brim_type",
            "enum",
            "brim kind",
            choices=(
                "auto_brim",
                "brim_ears",
                "outer_only",
                "inner_only",
                "outer_and_inner",
                "no_brim",
            ),
        ),
        Spec("brim_width", "float", "brim width, mm", lo=0, hi=30),
        Spec(
            "speed_scale", "scale", "multiplier on all print speeds (not travel)", lo=0.25, hi=1.5
        ),
    )
}

#: Process speed keys ``speed_scale`` multiplies (absolute mm/s values only; percentages and
#: unset values are left alone).
SPEED_KEYS = (
    "outer_wall_speed",
    "inner_wall_speed",
    "sparse_infill_speed",
    "internal_solid_infill_speed",
    "top_surface_speed",
    "initial_layer_speed",
    "initial_layer_infill_speed",
    "gap_infill_speed",
    "support_speed",
    "support_interface_speed",
    "bridge_speed",
)


def _fmt(x: float) -> str:
    return f"{x:.4f}".rstrip("0").rstrip(".") or "0"


def _first(v: Any) -> Any:
    return v[0] if isinstance(v, list) and v else v


def _number(key: str, v: Any) -> float:
    if isinstance(v, bool) or not isinstance(v, int | float | str):
        raise OverrideError(f"{key}: sayı bekleniyordu, {v!r} geldi")
    try:
        x = float(str(v).rstrip("%")) if isinstance(v, str) else float(v)
    except ValueError as e:
        raise OverrideError(f"{key}: sayı bekleniyordu, {v!r} geldi") from e
    if not math.isfinite(x):
        raise OverrideError(f"{key}: sonlu bir sayı olmalı")
    return x


def validate_overrides(
    overrides: Mapping[str, Any], machine: Mapping[str, Any], process: Mapping[str, Any]
) -> dict[str, str]:
    """Check ``overrides`` and return the process-profile patch to apply (config key -> string
    value, ``speed_scale`` expanded to the speed keys). Raises ``OverrideError``."""
    patch: dict[str, str] = {}
    for key, raw in overrides.items():
        spec = ALLOWED.get(key)
        if spec is None:
            raise OverrideError(
                f"izin verilmeyen ayar: {key!r}. İzin verilenler: {', '.join(sorted(ALLOWED))}"
            )
        if spec.kind == "bool":
            if raw in (True, 1, "1", "true", "True"):
                patch[key] = "1"
            elif raw in (False, 0, "0", "false", "False"):
                patch[key] = "0"
            else:
                raise OverrideError(f"{key}: açık/kapalı değeri bekleniyordu, {raw!r} geldi")
        elif spec.kind == "enum":
            if raw not in spec.choices:
                raise OverrideError(
                    f"{key}: {raw!r} geçersiz; seçenekler: {', '.join(spec.choices)}"
                )
            patch[key] = str(raw)
        elif spec.kind in ("int", "float", "percent", "scale"):
            x = _number(key, raw)
            lo, hi = spec.lo, spec.hi
            if spec.layer_height:
                lo, hi = _layer_bounds(spec, machine)
            if lo is not None and x < lo - 1e-9 or hi is not None and x > hi + 1e-9:
                raise OverrideError(f"{key}: {x:g} aralık dışı [{lo:g}, {hi:g}]")
            if spec.kind == "int":
                if x != int(x):
                    raise OverrideError(f"{key}: tam sayı olmalı")
                patch[key] = str(int(x))
            elif spec.kind == "percent":
                patch[key] = _fmt(x) + "%"
            elif spec.kind == "scale":
                for sk in SPEED_KEYS:
                    base = _first(process.get(sk))
                    if isinstance(base, int | float) and not isinstance(base, bool) and base > 0:
                        patch[sk] = _fmt(base * x)
            else:
                patch[key] = _fmt(x)
    return patch


def _layer_bounds(spec: Spec, machine: Mapping[str, Any]) -> tuple[float, float]:
    lo = float(spec.lo or 0.0)
    hi = float(spec.hi or 1.0)
    mn, mx = _first(machine.get("min_layer_height")), _first(machine.get("max_layer_height"))
    nozzle = _first(machine.get("nozzle_diameter"))
    if spec.key == "layer_height":
        if isinstance(mn, int | float):
            lo = max(lo, float(mn))
        if isinstance(mx, int | float):
            hi = min(hi, float(mx))
    if isinstance(nozzle, int | float):
        hi = min(hi, float(nozzle))
    return lo, hi


def describe() -> str:
    """One line per allowed key, for error messages and docs."""
    return "\n".join(f"{s.key}: {s.doc}" for s in ALLOWED.values())
