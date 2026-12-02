"""Smoke test: is this slicer safe to use?

A 20 mm cube is sliced with the stock profiles of several vendors and every result is checked
against what the independently resolved profiles say it must contain (``verify``), plus
geometry sanity. Exit code 0 proves nothing: OrcaSlicer 2.4.2 exits 0 yet silently drops
inherited settings (200 C instead of 220 C, 2 instead of 12 mm3/s).

The vendors differ on purpose in how their profiles are put together:

* Creality K2 Pro: plain ``inherits`` chain (machine, process and filament each 2-3 deep).
* Prusa MK4S: filaments use ``include`` besides ``inherits`` (PrusaSlicer heritage), High Temp
  plate; start G-code sets temperatures with plain M104/M109.
* Voron 2.4 350: the filament inherits from ANOTHER vendor (OrcaFilamentLibrary); Klipper-style
  start G-code with macros.
* Bambu Lab A1: filament restricted by a ``compatible_printers`` list, a different G-code
  layout (config block first, ``CHANGE_LAYER`` markers), many nested ancestors.
"""

from __future__ import annotations

import tempfile
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import trimesh
from pydantic import BaseModel, ConfigDict, Field

from cadai_core.backends.api import (
    ProfileKind,
    ProfileRef,
    SettingMismatch,
    SliceReport,
    SliceRequest,
)

from ._util import now_iso
from .gcode import GcodeError, parse_gcode
from .layout import SlicerInstall
from .orca import OrcaSlicerBackend
from .profiles import ProfileError, ProfileLibrary

CUBE_MM = 20.0
GOLDEN_REL_TOLERANCE = 0.10  # print time and filament may move this much between versions
#: Effective settings that must be IDENTICAL between the previous and the new version.
GOLDEN_EXACT_KEYS = (
    "nozzle_temperature",
    "nozzle_temperature_initial_layer",
    "bed_temperature",
    "bed_temperature_initial_layer",
    "layer_height",
    "initial_layer_print_height",
    "filament_max_volumetric_speed",
    "nozzle_diameter",
    "wall_loops",
    "sparse_infill_density",
)


@dataclass(frozen=True)
class SmokeSet:
    label: str
    vendor: str
    machine: str
    filament: str
    process: str
    bed_type: str
    why: str
    filament_vendor: str | None = None  # when the stock filament lives in another vendor


SMOKE_SETS: tuple[SmokeSet, ...] = (
    SmokeSet(
        "creality-k2pro",
        "Creality",
        "Creality K2 Pro 0.4 nozzle",
        "Generic PLA @K2 Pro-all",
        "0.20mm Standard @Creality K2 Pro 0.4 nozzle",
        "Textured PEI Plate",
        "plain inherits chains",
    ),
    SmokeSet(
        "prusa-mk4s",
        "Prusa",
        "Prusa MK4S 0.4 nozzle",
        "Generic PLA @Prusa MK4S",
        "0.20mm SPEED @MK4S 0.4",
        "High Temp Plate",
        "include + inherits (PrusaSlicer style)",
    ),
    SmokeSet(
        "voron-24-350",
        "Voron",
        "Voron 2.4 350 0.4 nozzle",
        "Generic PLA @System",
        "0.20mm Standard @Voron",
        "Textured PEI Plate",
        "cross-vendor inheritance, Klipper macros",
        filament_vendor="OrcaFilamentLibrary",
    ),
    SmokeSet(
        "bambu-a1",
        "BBL",
        "Bambu Lab A1 0.4 nozzle",
        "Bambu PLA Basic @BBL A1",
        "0.20mm Standard @BBL A1",
        "Textured PEI Plate",
        "compatible_printers list, other G-code layout",
    ),
)


class _M(BaseModel):
    model_config = ConfigDict(extra="ignore")


class SetResult(_M):
    label: str
    why: str = ""
    ok: bool
    error: str | None = None
    mismatches: list[SettingMismatch] = Field(default_factory=list)
    report: SliceReport | None = None
    seconds: float = 0.0


class SmokeResult(_M):
    slicer_version: str
    profile_tag: str
    ok: bool
    at: str
    sets: list[SetResult]
    #: Unexpected differences against the previous active version's report (warnings, not
    #: failures: a new version may legitimately change times).
    golden_warnings: list[str] = Field(default_factory=list)
    golden_against: str | None = None
    #: Set when the test could not run at all (profiles missing, slicer not executable).
    inconclusive: str | None = None

    def failures(self) -> list[str]:
        if self.inconclusive:
            return [f"inconclusive: {self.inconclusive}"]
        out = []
        for s in self.sets:
            if s.error:
                out.append(f"{s.label}: {s.error}")
            out += [
                f"{s.label}: {m.key} expected {m.expected} got {m.actual}" for m in s.mismatches
            ]
        return out


def _ref(kind: ProfileKind, vendor: str, name: str) -> ProfileRef:
    return ProfileRef(kind=kind, vendor=vendor, name=name)


def _smoke_checks(gcode: Path) -> list[SettingMismatch]:
    """Geometry and flow sanity that only a known cube allows."""
    facts = parse_gcode(gcode)
    cfg = facts.config
    out: list[SettingMismatch] = []
    first = float(str(cfg.get("initial_layer_print_height", "0.2")).split(",")[0])
    layer = float(str(cfg.get("layer_height", "0.2")).split(",")[0])
    want_layers = round((CUBE_MM - first) / layer) + 1
    if facts.layers != want_layers or (facts.layers_header and facts.layers_header != want_layers):
        out.append(
            SettingMismatch(
                key="smoke:layer_count",
                expected=want_layers,
                actual=[facts.layers, facts.layers_header],
            )
        )
    top = max(facts.layer_zs, default=0.0)
    if abs(top - CUBE_MM) > 0.011:
        out.append(SettingMismatch(key="smoke:top_z", expected=CUBE_MM, actual=top))
    area = [
        tuple(float(v) for v in p.lower().split("x"))
        for p in cfg.get("printable_area", "").split(",")
        if "x" in p
    ]
    if area and facts.bbox_xy:
        xs, ys = [a[0] for a in area], [a[1] for a in area]
        b = facts.bbox_xy
        if not (b[0] >= min(xs) and b[1] >= min(ys) and b[2] <= max(xs) and b[3] <= max(ys)):
            out.append(
                SettingMismatch(
                    key="smoke:inside_bed",
                    expected=[min(xs), min(ys), max(xs), max(ys)],
                    actual=list(b),
                )
            )
    # The bed temperature the file commands must be a usual one for the filament's type: a plate
    # the profile defines nothing for falls back to a generic default (PETG once got 45 C).
    import cadai_core.slicer.materials as materials  # noqa: PLR0402  (the module, not the package __init__: no import cycle)

    ftype = str(cfg.get("filament_type", "")).strip().strip('"').split(";")[0].split(",")[0]
    cls = materials.material_class(ftype)
    if cls and facts.bed_commanded:
        lo, hi = materials.RANGES[cls].bed
        bad = sorted(t for t in facts.bed_commanded if not lo <= t <= hi and t > 0)
        if bad:
            out.append(
                SettingMismatch(
                    key="smoke:bed_temperature_plausible",
                    expected=f"{cls}: {lo:g}-{hi:g}",
                    actual=bad,
                )
            )
    if not (facts.filament_mm and facts.filament_mm > 0 and facts.time_s and facts.time_s > 0):
        out.append(
            SettingMismatch(
                key="smoke:filament_and_time_positive",
                expected=">0",
                actual=[facts.filament_mm, facts.time_s],
            )
        )
    # A 20 mm cube's infill saturates the filament's volumetric limit; reaching only a fraction
    # of it means the limit was resolved wrongly (the 2.4.2 symptom: 2 instead of 12).
    limit = float(str(cfg.get("filament_max_volumetric_speed", "0")).split(",")[0] or 0)
    if limit and (facts.max_flow_mm3_s or 0) < 0.9 * limit:
        out.append(
            SettingMismatch(
                key="smoke:flow_reaches_limit",
                expected=f">= {0.9 * limit:.1f}",
                actual=facts.max_flow_mm3_s,
            )
        )
    return out


def run_set(
    backend: OrcaSlicerBackend, s: SmokeSet, cube: Path, work: Path, timeout_s: float
) -> SetResult:
    t0 = time.monotonic()

    def fail(error: str) -> SetResult:
        return SetResult(
            label=s.label, why=s.why, ok=False, error=error, seconds=round(time.monotonic() - t0, 2)
        )

    try:
        req = SliceRequest(
            model=str(cube),
            machine=_ref(ProfileKind.MACHINE, s.vendor, s.machine),
            filament=_ref(ProfileKind.FILAMENT, s.filament_vendor or s.vendor, s.filament),
            process=_ref(ProfileKind.PROCESS, s.vendor, s.process),
            bed_type=s.bed_type,
        )
        res = backend.slice(req, work / s.label, timeout_s)
        if not res.ok or not res.gcode:
            return fail(f"dilimleme başarısız: {res.error}")
        mism = [*backend.verify(req, res), *_smoke_checks(Path(res.gcode))]
    except (ProfileError, GcodeError, OSError) as e:  # a set whose profiles/output are unusable
        return fail(f"hazırlık başarısız: {e!r}")
    return SetResult(
        label=s.label,
        why=s.why,
        ok=not mism,
        mismatches=mism,
        report=res.report,
        seconds=round(time.monotonic() - t0, 2),
    )


def golden_compare(previous: SmokeResult, current: SmokeResult) -> list[str]:
    """Same fixed input, previous vs new version: list differences nobody asked for."""
    warnings: list[str] = []
    prev = {s.label: s for s in previous.sets if s.report}
    for s in current.sets:
        p = prev.get(s.label)
        if not p or not p.report or not s.report:
            continue
        a, b = p.report, s.report
        for name, x, y in (
            ("print_time_s", a.print_time_s, b.print_time_s),
            ("filament_mm", a.filament_mm, b.filament_mm),
            ("filament_g", a.filament_g, b.filament_g),
        ):
            if x and y is not None and abs(y - x) / x > GOLDEN_REL_TOLERANCE:
                warnings.append(f"{s.label}: {name} {x:g} -> {y:g} ({(y - x) / x:+.0%})")
        if a.layers != b.layers:
            warnings.append(f"{s.label}: layers {a.layers} -> {b.layers}")
        for k in GOLDEN_EXACT_KEYS:
            if a.effective.get(k) != b.effective.get(k):
                warnings.append(f"{s.label}: {k} {a.effective.get(k)!r} -> {b.effective.get(k)!r}")
    return warnings


def run_smoke(
    install: SlicerInstall,
    library: ProfileLibrary,
    *,
    sets: Sequence[SmokeSet] = SMOKE_SETS,
    previous: SmokeResult | None = None,
    workroot: Path | None = None,
    timeout_s: float = 300.0,
) -> SmokeResult:
    backend = OrcaSlicerBackend(install, library)
    results: list[SetResult] = []
    with tempfile.TemporaryDirectory(prefix="smoke-", dir=workroot) as td:
        cube = Path(td) / "cube.stl"
        trimesh.creation.box((CUBE_MM,) * 3).export(cube)
        for s in sets:
            results.append(run_set(backend, s, cube, Path(td), timeout_s))
    out = SmokeResult(
        slicer_version=install.version,
        profile_tag=library.tag,
        ok=all(r.ok for r in results),
        at=now_iso(),
        sets=results,
    )
    if previous is not None and previous.slicer_version != install.version:
        out.golden_against = previous.slicer_version
        out.golden_warnings = golden_compare(previous, out)
    return out
