"""Shared helpers for the build123d reference models.

Every reference script NN-slug.py defines:
    PART_ID, LEVEL
    build(shift=0.0, drop=False) -> build123d Part   (shift/drop are test-only mutations)
    SOLID, VOID : lists of (xyz, label)
    ANALYTIC    : closed-form volume or None
and ends with `if __name__ == "__main__": main(sys.modules[__name__])`.
"""
from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

import numpy as np
import trimesh
from build123d import *  # noqa: F401,F403
from build123d import export_stl

BENCH = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BENCH))
import validate  # noqa: E402

BUILD_DIR = BENCH / ".build"
EXPECTED_DIR = BENCH / "expected"

# Tolerance policy (see README): STL tessellation only shrinks curved volumes by a
# fraction of a percent; 2 % covers a coarse modeller mesh and still rejects a 3 % scale error.
VOLUME_TOL_REL = 0.02
BBOX_TOL_MM = 0.3
MIN_SURFACE_DIST = 0.5


CCM = (Align.CENTER, Align.CENTER, Align.MIN)
MMM = (Align.MIN, Align.MIN, Align.MIN)


def cyl(r, h, x=0.0, y=0.0, z=0.0):
    """Vertical cylinder, base circle centred at (x, y, z)."""
    return Pos(x, y, z) * Cylinder(r, h, align=CCM)


def box(x0, x1, y0, y1, z0, z1):
    """Axis-aligned box from min/max coordinates."""
    return Pos(x0, y0, z0) * Box(x1 - x0, y1 - y0, z1 - z0, align=MMM)


def prism(pts3, vec):
    """Extrude the planar polygon `pts3` (3-D points) along vector `vec`."""
    face = Face(Wire.make_polygon([Vector(*p) for p in pts3], close=True))
    return Solid.extrude(face, Vector(*vec))


def export(part, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    export_stl(part, str(path), tolerance=0.002, angular_tolerance=0.05)


def hole_pts(center, axis: str, r: float, ring_void: bool = True, ring_solid: bool = True,
             label: str = "hole", outer: float | None = None):
    """Points around a hole of radius r whose axis is `axis` ('x'|'y'|'z') through `center`.

    void : the axis point plus four points at r-0.6 (so a shifted or too-small hole is caught),
    solid: four points at r+0.6 (or `outer`) from the axis (so a shifted or too-large hole eats into them).
    """
    c = np.array(center, float)
    a = "xyz".index(axis)
    u, v = [i for i in range(3) if i != a]
    solid, void = [], [(tuple(c), f"{label} axis")]
    d_in = r - 0.6 if r >= 1.3 else 0.6 * r  # keeps >= 0.6 mm from the wall
    d_out = outer if outer is not None else r + 0.6
    for k, (du, dv) in enumerate([(1, 0), (-1, 0), (0, 1), (0, -1)]):
        p_in, p_out = c.copy(), c.copy()
        p_in[u] += du * d_in; p_in[v] += dv * d_in
        p_out[u] += du * d_out; p_out[v] += dv * d_out
        if ring_void:
            void.append((tuple(p_in), f"{label} inner {k}"))
        if ring_solid:
            solid.append((tuple(p_out), f"{label} rim {k}"))
    return solid, void


def merge(*groups):
    s, v = [], []
    for gs, gv in groups:
        s += gs; v += gv
    return s, v


def _r(p):
    return [round(float(x), 4) for x in p]


def main(mod) -> None:
    part = mod.build()
    assert part.is_valid, "reference solid invalid"
    assert len(part.solids()) == 1, f"expected 1 solid, got {len(part.solids())}"
    brep_vol = float(part.volume)
    stl = BUILD_DIR / f"{mod.PART_ID}.stl"
    export(part, stl)
    mesh = trimesh.load(str(stl), file_type="stl", force="mesh")
    assert mesh.is_watertight, "reference STL not watertight"
    stl_vol = float(mesh.volume)
    bb = mesh.bounds
    bb_b = part.bounding_box()
    bmin = [bb_b.min.X, bb_b.min.Y, bb_b.min.Z]
    bmax = [bb_b.max.X, bb_b.max.Y, bb_b.max.Z]
    assert np.allclose(bb[0], bmin, atol=0.02) and np.allclose(bb[1], bmax, atol=0.02), (bb, bmin, bmax)
    bmin = [round(x, 4) for x in bb[0]]; bmax = [round(x, 4) for x in bb[1]]
    # snap bbox to 0.001 (mesh vertices lie on the exact surface at extremes)

    assert len(mod.SOLID) >= 4 and len(mod.VOID) >= 4, "need >=4 solid and >=4 void points"
    exp_pts = {"solid": mod.SOLID, "void": mod.VOID}
    # 1) points are on the right side, 2) none closer than 0.5 mm to the surface
    for kind, want in (("solid", True), ("void", False)):
        pts = np.array([p for p, _ in exp_pts[kind]], float)
        inside = validate.points_inside(mesh, pts)
        for (p, lab), ins in zip(exp_pts[kind], inside):
            assert bool(ins) == want, f"{mod.PART_ID}: {kind} point {p} ({lab}) on wrong side"
        _, dist, _ = trimesh.proximity.closest_point(mesh, pts)
        for (p, lab), d in zip(exp_pts[kind], dist):
            assert d >= MIN_SURFACE_DIST - 1e-6, f"{mod.PART_ID}: {kind} point {p} ({lab}) only {d:.3f} mm from surface"

    analytic = getattr(mod, "ANALYTIC", None)
    meta = {"level": mod.LEVEL, "brep_volume": round(brep_vol, 3), "stl_volume": round(stl_vol, 3),
            "stl_vs_brep_rel": round((stl_vol - brep_vol) / brep_vol, 6)}
    if analytic is not None:
        meta["analytic_volume"] = round(analytic, 3)
        meta["analytic_vs_brep_rel"] = round((analytic - brep_vol) / brep_vol, 6)
        assert abs(analytic - brep_vol) / brep_vol < 0.005, f"{mod.PART_ID}: analytic {analytic} vs brep {brep_vol}"
    else:
        meta["analytic_volume"] = None

    exp = {
        "part": mod.PART_ID,
        "units": "mm",
        "volume": {"value": round(brep_vol, 3), "tol_rel": VOLUME_TOL_REL},
        "bbox": {"min": bmin, "max": bmax, "tol": BBOX_TOL_MM},
        "components": 1,
        "solid_points": [{"p": _r(p), "label": l} for p, l in mod.SOLID],
        "void_points": [{"p": _r(p), "label": l} for p, l in mod.VOID],
        "meta": meta,
    }
    EXPECTED_DIR.mkdir(exist_ok=True)
    text = json.dumps(exp, indent=1)
    text = re.sub(r"\[\s+(-?[\d.]+),\s+(-?[\d.]+),\s+(-?[\d.]+)\s+\]", r"[\1, \2, \3]", text)
    (EXPECTED_DIR / f"{mod.PART_ID}.json").write_text(text + "\n")
    print(f"{mod.PART_ID}: brep={brep_vol:.2f} stl={stl_vol:.2f} analytic={analytic if analytic is None else round(analytic,2)} "
          f"solid={len(mod.SOLID)} void={len(mod.VOID)}")
