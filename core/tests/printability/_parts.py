"""Test parts built with trimesh/manifold3d, with analytically known geometry."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import trimesh
from shapely.geometry import Polygon

from cadai_core.backends.api import PrinterLimits, ProfileKind, ProfileRef
from cadai_core.printing import Calibration, Finding, FindingKind, Orientation, PrintSetup


def ref(kind: ProfileKind, name: str) -> ProfileRef:
    return ProfileRef(kind=kind, vendor="Test", name=name)


MACHINE = ref(ProfileKind.MACHINE, "Test machine 0.4")
PROCESS = ref(ProfileKind.PROCESS, "Test process 0.20")


def setup(filament: str = "Generic PLA") -> PrintSetup:
    return PrintSetup(
        machine=MACHINE,
        filament=ref(ProfileKind.FILAMENT, filament),
        process=PROCESS,
        bed_type="Textured PEI Plate",
    )


def limits(**kw) -> PrinterLimits:
    base = {
        "build_volume_mm": (250.0, 210.0, 220.0),
        "nozzle_diameter_mm": 0.4,
        "line_width_mm": 0.45,
        "layer_height_mm": 0.2,
        "bed_type": "Textured PEI Plate",
    }
    return PrinterLimits(**{**base, **kw})


def calibration(filament: str = "Generic PLA", **kw) -> Calibration:
    """Values passed here are the ones the test wants applied: they count as measured."""
    kw.setdefault("measured", bool(kw))
    return Calibration(machine=MACHINE, filament=ref(ProfileKind.FILAMENT, filament), **kw)


def modelled() -> Orientation:
    """The model exactly as drawn (identity rotation); the analysis only reads ``rpy_deg``."""
    return Orientation(
        rpy_deg=(0.0, 0.0, 0.0),
        label="modellendiği gibi",
        support_volume_mm3=0,
        overhang_area_mm2=0,
        bed_contact_mm2=0,
        height_mm=1,
        fits=True,
        score=0,
        reason="test",
    )


def at_rpy(rpy) -> Orientation:
    return modelled().model_copy(update={"rpy_deg": tuple(rpy), "label": "test"})


# ------------------------------------------------------------------ shapes


def box(x: float, y: float, z: float, at=(0.0, 0.0, 0.0)) -> trimesh.Trimesh:
    """Axis-aligned box with its minimum corner at ``at``."""
    b = trimesh.creation.box((x, y, z))
    b.apply_translation(np.asarray(at, float) + np.array([x, y, z]) / 2)
    return b


def cylinder(r: float, h: float, axis: str = "z", at=(0.0, 0.0, 0.0), sections: int = 64):
    """Cylinder whose axis is X, Y or Z; ``at`` is the centre of its base."""
    c = trimesh.creation.cylinder(radius=r, height=h, sections=sections)
    c.apply_translation([0, 0, h / 2])
    if axis == "x":
        c.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [0, 1, 0]))
    elif axis == "y":
        c.apply_transform(trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0]))
    c.apply_translation(at)
    return c


def union(*ms: trimesh.Trimesh) -> trimesh.Trimesh:
    return trimesh.boolean.union(list(ms), engine="manifold")


def difference(a: trimesh.Trimesh, *ms: trimesh.Trimesh) -> trimesh.Trimesh:
    return trimesh.boolean.difference([a, *ms], engine="manifold")


def ramp(alpha_deg: float, h: float = 20, w: float = 10, d: float = 30) -> trimesh.Trimesh:
    """Prism leaning outward: its left face overhangs ``alpha_deg`` from vertical.

    That face has area ``h / cos(alpha) * d``.
    """
    t = h * np.tan(np.radians(alpha_deg))
    m = trimesh.creation.extrude_polygon(Polygon([(0, 0), (w, 0), (w, h), (-t, h)]), d)
    m.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0]))
    m.apply_translation(-m.bounds[0])
    return m


def ramp_area(alpha_deg: float, h: float = 20, d: float = 30) -> float:
    return h / float(np.cos(np.radians(alpha_deg))) * d


def t_part(bar=(40.0, 20.0, 10.0), stem=(10.0, 20.0, 30.0)) -> trimesh.Trimesh:
    """T standing on its stem: the bar overhangs ``(bar_x - stem_x) / 2`` on each side."""
    sx = (bar[0] - stem[0]) / 2
    return union(box(*stem, at=(sx, 0, 0)), box(*bar, at=(0, 0, stem[2])))


def save(m: trimesh.Trimesh, directory: Path, name: str) -> Path:
    p = directory / f"{name}.stl"
    m.export(p)
    return p


def kinds(report, kind: FindingKind) -> list[Finding]:
    return [f for f in report.findings if f.kind is kind]


def one(report, kind: FindingKind) -> Finding:
    got = kinds(report, kind)
    assert len(got) == 1, f"{kind}: {[f.message for f in report.findings]}"
    return got[0]
