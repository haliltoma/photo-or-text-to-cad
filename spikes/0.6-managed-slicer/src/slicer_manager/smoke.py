"""Smoke test: slice a cube with stock profiles and compare the G-code with what the
independently resolved profile chain says it must contain.

Exit code 0 proves nothing: OrcaSlicer 2.4.2 exits 0 yet silently drops the inherited values
(200 C instead of 220 C, 2 instead of 12 mm3/s). So every check reads the G-code itself.
"""

from __future__ import annotations

import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import gcode as gc
from .inherit import BED_TEMP_INITIAL_KEY, BED_TEMP_KEY, expected_values
from .profiles import ProfileSet, ProfileSource
from .slicer import Slicer, slice_model
from .stl import write_cube_stl

CUBE_SIZE = 20.0
# Two vendors, two printer families: nothing here is specific to one machine.
SCENARIOS = [
    ProfileSet("Creality", "Creality K2 Pro 0.4 nozzle",
               "0.20mm Standard @Creality K2 Pro 0.4 nozzle", "Generic PLA @K2 Pro-all",
               "Textured PEI Plate", "creality-k2pro"),
    ProfileSet("Prusa", "Prusa MK4S 0.4 nozzle", "0.20mm SPEED @MK4S 0.4",
               "Generic PLA @Prusa MK4S", "High Temp Plate", "prusa-mk4s"),
]


@dataclass
class Check:
    name: str
    ok: bool
    expected: object = None
    actual: object = None


@dataclass
class ScenarioResult:
    label: str
    ok: bool
    checks: list[Check] = field(default_factory=list)
    report: dict = field(default_factory=dict)
    error: str | None = None


@dataclass
class SmokeResult:
    slicer_version: str
    profile_tag: str
    ok: bool
    scenarios: list[ScenarioResult]

    def failures(self) -> list[str]:
        out = []
        for s in self.scenarios:
            if s.error:
                out.append(f"{s.label}: {s.error}")
            out += [f"{s.label}: {c.name} expected {c.expected} got {c.actual}"
                    for c in s.checks if not c.ok]
        return out

    def as_dict(self) -> dict:
        return asdict(self)


def _close(a, b, tol=1e-6) -> bool:
    return a is not None and b is not None and abs(a - b) <= tol


def _area(raw) -> list[tuple[float, float]]:
    pts = []
    for p in (raw if isinstance(raw, list) else gc.split_values(raw)):
        x, y = p.lower().split("x")
        pts.append((float(x), float(y)))
    return pts


def check_gcode(exp: dict, machine_values: dict, bed_type: str, path: Path,
                saturated_flow: bool) -> tuple[list[Check], gc.GcodeReport]:
    text = path.read_text(errors="replace")
    rep = gc.report(path)
    cfg = gc.parse_config(text)
    cs: list[Check] = []

    def num(key):  # value in the G-code's effective-config dump
        return gc.first_number(cfg[key]) if key in cfg else None

    pairs = {
        "nozzle_temperature": "nozzle_temperature",
        "nozzle_temperature_initial_layer": "nozzle_temperature_initial_layer",
        "bed_temperature": BED_TEMP_KEY[bed_type],
        "bed_temperature_initial_layer": BED_TEMP_INITIAL_KEY[bed_type],
        "layer_height": "layer_height",
        "initial_layer_print_height": "initial_layer_print_height",
        "filament_max_volumetric_speed": "filament_max_volumetric_speed",
        "nozzle_diameter": "nozzle_diameter",
        "filament_diameter": "filament_diameter",
    }
    for k, cfg_key in pairs.items():
        cs.append(Check(f"config:{k}", _close(num(cfg_key), exp[k]), exp[k], num(cfg_key)))
    cs.append(Check("config:curr_bed_type", cfg.get("curr_bed_type") == bed_type, bed_type,
                    cfg.get("curr_bed_type")))
    want_area = _area(machine_values["printable_area"])
    got_area = _area(cfg["printable_area"]) if "printable_area" in cfg else None
    cs.append(Check("config:printable_area", got_area == want_area, want_area, got_area))

    # What the printer is really told to do (G-code body), not only the settings echo.
    body = gc.temps_in_body(text)
    cs.append(Check("body:nozzle_temp_commanded", exp["nozzle_temperature_initial_layer"] in body["nozzle"]
                    and exp["nozzle_temperature"] in body["nozzle"],
                    sorted({exp["nozzle_temperature_initial_layer"], exp["nozzle_temperature"]}),
                    sorted(body["nozzle"])))
    cs.append(Check("body:bed_temp_commanded", exp["bed_temperature_initial_layer"] in body["bed"],
                    exp["bed_temperature_initial_layer"], sorted(body["bed"])))

    # Geometry / sanity
    n_layers = round((CUBE_SIZE - exp["initial_layer_print_height"]) / exp["layer_height"]) + 1
    cs.append(Check("geometry:layer_count", rep.layers_counted == n_layers and rep.layers_header == n_layers,
                    n_layers, [rep.layers_counted, rep.layers_header]))
    cs.append(Check("geometry:max_z", _close(rep.max_z, CUBE_SIZE, 0.011), CUBE_SIZE, rep.max_z))
    xs = [p[0] for p in want_area]
    ys = [p[1] for p in want_area]
    inside = rep.bbox_xy is not None and rep.bbox_xy[0] >= min(xs) and rep.bbox_xy[1] >= min(ys) \
        and rep.bbox_xy[2] <= max(xs) and rep.bbox_xy[3] <= max(ys)
    cs.append(Check("geometry:inside_bed", inside, [min(xs), min(ys), max(xs), max(ys)], rep.bbox_xy))
    cs.append(Check("stats:filament_and_time_positive",
                    bool(rep.filament_mm and rep.filament_mm > 0 and rep.time_s and rep.time_s > 0),
                    ">0", [rep.filament_mm, rep.time_s]))
    # Observed flow rate derived from the moves themselves: never above the filament limit...
    lim = exp["filament_max_volumetric_speed"]
    cs.append(Check("flow:observed_max_not_above_limit",
                    rep.max_flow_mm3_s is not None and rep.max_flow_mm3_s <= lim * 1.02, f"<= {lim}",
                    rep.max_flow_mm3_s))
    # ...and, where the profile is flow-bound (cube infill saturates the limit), reaching it.
    if saturated_flow:
        cs.append(Check("flow:observed_max_reaches_limit",
                        rep.max_flow_mm3_s is not None and rep.max_flow_mm3_s >= lim * 0.9,
                        f">= {lim * 0.9:.1f}", rep.max_flow_mm3_s))
    return cs, rep


SATURATED = {"creality-k2pro": True, "prusa-mk4s": True}  # verified experimentally, see REPORT.md


def run_scenario(slicer: Slicer, src: ProfileSource, sc: ProfileSet, work: Path,
                 timeout: float = 300.0) -> ScenarioResult:
    try:
        m, p, f = src.materialize_tree(sc.vendor, sc.machine, sc.process, sc.filament, work / "profiles")
        rm, _ = src.resolve("machine", sc.machine, sc.vendor)
        rp, _ = src.resolve("process", sc.process, sc.vendor)
        rf, _ = src.resolve("filament", sc.filament, sc.vendor)
        exp = expected_values(rm.values, rp.values, rf.values, sc.bed_type)
    except Exception as e:  # profile source problems are test infrastructure errors, not slicer ones
        return ScenarioResult(sc.label, False, error=f"profile setup failed: {e!r}")
    cube = write_cube_stl(work / "cube.stl", CUBE_SIZE)
    r = slice_model(slicer, cube, m, p, [f], sc.bed_type, work, timeout=timeout)
    if r.timed_out or r.returncode != 0 or r.gcode is None:
        return ScenarioResult(sc.label, False, error=(
            f"slicer failed: rc={r.returncode} timed_out={r.timed_out} gcode={r.gcode} "
            f"stderr={r.stderr.strip()[-300:]!r}"))
    checks, rep = check_gcode(exp, rm.values, sc.bed_type, r.gcode, SATURATED.get(sc.label, False))
    checks.insert(0, Check("exit_code", True, 0, r.returncode))
    return ScenarioResult(sc.label, all(c.ok for c in checks), checks, rep.as_dict())


def run(slicer: Slicer, profile_tag: str, scenarios: list[ProfileSet] | None = None,
        workroot: Path | None = None, timeout: float = 300.0) -> SmokeResult:
    src = ProfileSource(profile_tag)
    results = []
    with tempfile.TemporaryDirectory(prefix="smoke-", dir=workroot) as td:
        for sc in scenarios or SCENARIOS:
            results.append(run_scenario(slicer, src, sc, Path(td) / sc.label, timeout))
    return SmokeResult(slicer.version, src.tag, all(s.ok for s in results), results)
