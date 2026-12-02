"""Read facts from an OrcaSlicer G-code file. Needed because macOS writes no result.json."""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

CONFIG_LINE = re.compile(r"^; ([A-Za-z0-9_]+) = (.*)$")
TIME_PART = re.compile(r"(\d+)\s*([dhms])")
_SECONDS = {"d": 86400, "h": 3600, "m": 60, "s": 1}


def parse_config(text: str) -> dict[str, str]:
    """The `; key = value` dump between CONFIG_BLOCK_START and CONFIG_BLOCK_END: the slicer's
    *effective* settings after it resolved every profile and inheritance."""
    out: dict[str, str] = {}
    inside = False
    for line in text.splitlines():
        if line.startswith("; CONFIG_BLOCK_START"):
            inside = True
        elif line.startswith("; CONFIG_BLOCK_END"):
            break
        elif inside:
            m = CONFIG_LINE.match(line)
            if m:
                out[m.group(1)] = m.group(2).strip()
    return out


def parse_duration(s: str) -> int:
    parts = TIME_PART.findall(s)
    if not parts:
        raise ValueError(f"unparseable duration {s!r}")
    return sum(int(n) * _SECONDS[u] for n, u in parts)


def split_values(raw: str) -> list[str]:
    return [v.strip().strip('"') for v in re.split(r"[;,]", raw) if v.strip()]


def first_number(raw: str) -> float:
    return float(split_values(raw)[0])


@dataclass
class Flow:
    max_mm3_s: float = 0.0
    max_speed_mm_s: float = 0.0
    extrusion_moves: int = 0
    min_x: float = math.inf
    max_x: float = -math.inf
    min_y: float = math.inf
    max_y: float = -math.inf


def analyse_moves(text: str, filament_diameter: float, relative_e: bool) -> Flow:
    """Walk the G1 moves; per extruding move volumetric flow = dE * area * speed / length."""
    area = math.pi * (filament_diameter / 2) ** 2
    x = y = 0.0
    e_abs = 0.0
    f = 0.0
    rel = relative_e
    flow = Flow()
    for line in text.splitlines():
        if not line or line[0] in ";":
            continue
        code = line.split(";", 1)[0].split()
        if not code:
            continue
        c = code[0]
        if c == "M83":
            rel = True
        elif c == "M82":
            rel = False
        elif c == "G92":
            for w in code[1:]:
                if w[0] == "E":
                    e_abs = float(w[1:] or 0)
        elif c in ("G0", "G1"):
            nx, ny, e, nf = x, y, None, None
            for w in code[1:]:
                try:
                    v = float(w[1:])
                except ValueError:
                    continue
                if w[0] == "X": nx = v
                elif w[0] == "Y": ny = v
                elif w[0] == "E": e = v
                elif w[0] == "F": nf = v
            if nf is not None:
                f = nf
            de = 0.0
            if e is not None:
                de = e if rel else e - e_abs
                if not rel:
                    e_abs = e
            length = math.hypot(nx - x, ny - y)
            if de > 0 and length > 1e-6:
                speed = f / 60.0
                flow.extrusion_moves += 1
                flow.max_mm3_s = max(flow.max_mm3_s, de * area * speed / length)
                flow.max_speed_mm_s = max(flow.max_speed_mm_s, speed)
                for px in (x, nx):
                    flow.min_x, flow.max_x = min(flow.min_x, px), max(flow.max_x, px)
                for py in (y, ny):
                    flow.min_y, flow.max_y = min(flow.min_y, py), max(flow.max_y, py)
            x, y = nx, ny
    return flow


def model_moves(text: str) -> str:
    """Only the sliced part: from the first layer change to the end of the last layer. Start
    G-code (prime line, purge) is machine-profile text, not slicer output, and would pollute
    both the flow figure and the bounding box."""
    body = text.split("; CONFIG_BLOCK_START", 1)[0]
    i = body.find(";LAYER_CHANGE")
    body = body[i:] if i >= 0 else body
    end = re.search(r"^; (?:filament end gcode|MACHINE_END_GCODE_START|EXECUTABLE_BLOCK_END)", body, re.M)
    return body[:end.start()] if end else body


def temps_in_body(text: str) -> dict[str, set[float]]:
    """Temperatures the printer is actually told to reach (M104/M109 nozzle, M140/M190 bed),
    taken from the executable part only (config dump excluded)."""
    nozzle: set[float] = set()
    bed: set[float] = set()
    for line in text.split("; CONFIG_BLOCK_START", 1)[0].splitlines():
        m = re.match(r"^(M104|M109|M140|M190)\b.*?\bS(\d+(?:\.\d+)?)", line)
        if m:
            (nozzle if m.group(1) in ("M104", "M109") else bed).add(float(m.group(2)))
    return {"nozzle": nozzle, "bed": bed}


@dataclass
class GcodeReport:
    slicer: str
    time_s: int | None
    filament_mm: float | None
    filament_cm3: float | None
    filament_g: float | None
    layers_header: int | None
    layers_counted: int
    layer_height: float | None
    max_z: float | None
    settings: dict = field(default_factory=dict)
    max_flow_mm3_s: float | None = None
    max_speed_mm_s: float | None = None
    bbox_xy: list | None = None

    def as_dict(self) -> dict:
        return asdict(self)


REPORT_KEYS = ("curr_bed_type", "nozzle_temperature", "nozzle_temperature_initial_layer",
               "layer_height", "initial_layer_print_height", "filament_max_volumetric_speed",
               "nozzle_diameter", "filament_diameter", "printable_area", "filament_type",
               "printer_model", "print_settings_id", "filament_settings_id", "printer_settings_id",
               "sparse_infill_density", "wall_loops", "gcode_flavor")


def _search(pattern: str, text: str) -> str | None:
    m = re.search(pattern, text, re.M)
    return m.group(1).strip() if m else None


def report(path: Path) -> GcodeReport:
    text = Path(path).read_text(errors="replace")
    cfg = parse_config(text)
    t = _search(r"^; estimated printing time \(normal mode\) = (.+)$", text)

    def num(pat):
        v = _search(pat, text)
        return float(split_values(v)[0]) if v else None

    layers_h = _search(r"^; total layer number: (\d+)", text)
    zs = re.findall(r"^;Z:([\d.]+)$", text, re.M)
    fd = first_number(cfg["filament_diameter"]) if "filament_diameter" in cfg else 1.75
    flow = analyse_moves(model_moves(text), fd,
                         cfg.get("use_relative_e_distances", "1") == "1")
    return GcodeReport(
        slicer=_search(r"^; generated by (.+?) on ", text) or "?",
        time_s=parse_duration(t) if t else None,
        filament_mm=num(r"^; filament used \[mm\] = (.+)$"),
        filament_cm3=num(r"^; filament used \[cm3\] = (.+)$"),
        filament_g=num(r"^; filament used \[g\] = (.+)$"),
        layers_header=int(layers_h) if layers_h else None,
        layers_counted=len(set(zs)),
        layer_height=first_number(cfg["layer_height"]) if "layer_height" in cfg else None,
        max_z=max((float(z) for z in zs), default=None),
        settings={k: cfg[k] for k in REPORT_KEYS if k in cfg},
        max_flow_mm3_s=round(flow.max_mm3_s, 3) if flow.extrusion_moves else None,
        max_speed_mm_s=round(flow.max_speed_mm_s, 1) if flow.extrusion_moves else None,
        bbox_xy=[flow.min_x, flow.min_y, flow.max_x, flow.max_y] if flow.extrusion_moves else None,
    )
