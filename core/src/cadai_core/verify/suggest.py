"""Draft expectations from an existing model.

For the AI to check its own numbers while writing a brief, and for tests. The result is a
plain dict that validates as ``cadai_core.brief.Expectations``. It is a *draft*: it describes
what the model is, not what the user asked for, so a brief built from it only proves the
model equals itself until a person or the analysis station has compared it with the request.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import trimesh

import cadai_core.verify._mesh as _mesh  # noqa: PLR0402  (the module, not the package __init__: no import cycle)
from cadai_core.backends.api import Feature, Measurements

SAFE_CLEARANCE_MM = 0.5
SECTION_TOL_REL = 0.005
SECTION_FRACTIONS = (0.5, 0.27, 0.73, 0.4, 0.6)
MAX_POINTS_PER_KIND = 12
_SAMPLES = 700


def _dim(value: float, tol: float = 0.2) -> dict[str, Any]:
    return {"value": round(float(value), 3), "tol": tol, "unit": "mm", "source": "derived"}


def _r(v, n: int = 3) -> list[float]:
    return [round(float(c), n) for c in v]


def suggest_expectations(
    measurements: Measurements, features: Sequence[Feature], mesh_path: Path
) -> dict[str, Any]:
    cm = _mesh.load_clean(Path(mesh_path))
    mesh = cm.mesh if cm.usable else None
    lo, hi = np.array(measurements.bbox_min), np.array(measurements.bbox_max)
    out: dict[str, Any] = {
        "size": [_dim(hi[i] - lo[i]) for i in range(3)],
        "bbox_min": _r(lo),
        "volume_mm3": round(measurements.volume_mm3, 3),
        "solids": max(1, measurements.solids),
        "holes": _holes(features, mesh),
    }
    if mesh is None:
        return out
    solid, void, thin = _points(mesh)
    # hole axes: a void point inside each hole and a solid ring point beside it
    for h in out["holes"]:
        solid_h, void_h = _hole_points(h, mesh)
        solid = solid_h + solid
        void = void_h + void
    out["solid_points"] = _spread(solid)
    out["void_points"] = _spread(void)
    out["sections"] = _sections(mesh, lo, hi)
    if thin is not None:
        out["min_wall_mm"] = round(0.9 * thin, 2)
    return out


# ------------------------------------------------------------------ holes


def _holes(features: Sequence[Feature], mesh) -> list[dict[str, Any]]:
    cyl = [f for f in features if f.kind == "cylinder_hole" and f.axis and f.radius_mm]
    kept: list[Feature] = []
    for f in cyl:  # steps of one counterbored hole: keep the narrowest
        fa, o = _mesh.unit(f.axis), np.array(f.origin)
        twin = next(
            (
                k
                for k in kept
                if abs(float(_mesh.unit(k.axis) @ fa)) > 0.9999
                and float(np.linalg.norm(np.cross(o - np.array(k.origin), fa))) <= 0.1
            ),
            None,
        )
        if twin is None:
            kept.append(f)
        elif (f.radius_mm or 0) < (twin.radius_mm or 0):
            kept[kept.index(twin)] = f
    holes = []
    for n, f in enumerate(kept, start=1):
        fa, o = _mesh.unit(f.axis), np.array(f.origin)
        depth = float(f.depth_mm or 0.0)
        end_a, end_b = o + fa * depth / 2, o - fa * depth / 2  # ends along +fa / -fa
        open_a = open_b = True
        if mesh is not None:
            probes = np.array([end_a + fa * 0.3, end_b - fa * 0.3])
            open_a, open_b = (not v for v in _mesh.points_inside(mesh, probes))
        through = open_a and open_b
        if through:
            # enter from the side that keeps the axis pointing "down" (-dominant component)
            k = int(np.argmax(np.abs(fa)))
            into = -fa if fa[k] > 0 else fa
            entry = end_a if into @ fa < 0 else end_b
        elif open_a:
            entry, into = end_a, -fa
        else:
            entry, into = end_b, fa
        holes.append(
            {
                "id": str(n),
                "diameter": _dim(2 * (f.radius_mm or 0.0)),
                "position": _r(entry),
                "axis": _r(into, 6),
                "through": through,
                "depth": None if through else _dim(depth),
            }
        )
    return holes


def _hole_points(h: dict[str, Any], mesh):
    p, a = np.array(h["position"]), np.array(h["axis"])
    r = h["diameter"]["value"] / 2
    depth = h["depth"]["value"] if h["depth"] else None
    s = 0.5 * depth if depth else 1.0
    mid = p + a * s
    void, solid = [], []
    if r >= SAFE_CLEARANCE_MM + 0.05:
        void.append(mid)
    _, u, _ = _mesh.plane_basis(a)
    solid.append(mid + u * (r + SAFE_CLEARANCE_MM + 0.2))
    return _safe(mesh, solid, True), _safe(mesh, void, False)


# ------------------------------------------------------------------ points


def _safe(mesh, pts, want_inside: bool) -> list[np.ndarray]:
    if not len(pts):
        return []
    arr = np.array(pts)
    inside = _mesh.points_inside(mesh, arr)
    dist = _mesh.surface_distance(mesh, arr)
    return [
        arr[i]
        for i in range(len(arr))
        if bool(inside[i]) == want_inside and dist[i] >= SAFE_CLEARANCE_MM
    ]


def _points(mesh: trimesh.Trimesh):
    pts, fi = trimesh.sample.sample_surface(mesh, _SAMPLES, seed=1)
    nrm = mesh.face_normals[fi]
    eps = 1e-4
    inward = _mesh.ray_hits(mesh, pts - nrm * eps, -nrm)
    outward = _mesh.ray_hits(mesh, pts + nrm * eps, nrm)
    solid_c, void_c, thick = [], [], []
    for p, n, hi, ho in zip(pts, nrm, inward, outward, strict=True):
        if len(hi) and hi[0] > 2 * SAFE_CLEARANCE_MM:
            solid_c.append(p - n * hi[0] / 2)
        if len(hi):
            thick.append(hi[0])
        if len(ho) and ho[0] > 2 * SAFE_CLEARANCE_MM:
            void_c.append(p + n * ho[0] / 2)
    thin = None
    if thick:
        t = np.sort(np.array(thick))
        thin = float(t[max(1, int(0.005 * len(t)))]) if len(t) > 3 else None
    return _safe(mesh, solid_c, True), _safe(mesh, void_c, False), thin


def _spread(cands: list[np.ndarray], limit: int = MAX_POINTS_PER_KIND) -> list[list[float]]:
    """Keep the explicit candidates first, then fill with the farthest remaining ones."""
    if not cands:
        return []
    chosen = [cands[0]]
    rest = cands[1:]
    while rest and len(chosen) < limit:
        d = np.array([min(np.linalg.norm(c - q) for q in chosen) for c in rest])
        k = int(np.argmax(d))
        if d[k] < 1.0:
            break
        chosen.append(rest.pop(k))
    return [_r(c) for c in chosen]


# ------------------------------------------------------------------ sections


def _sections(mesh: trimesh.Trimesh, lo: np.ndarray, hi: np.ndarray) -> list[dict[str, Any]]:
    out = []
    for k, name in enumerate("xyz"):
        normal = np.eye(3)[k]
        found = 0
        for frac in SECTION_FRACTIONS:
            point = lo + (hi - lo) * 0.5
            point[k] = lo[k] + (hi[k] - lo[k]) * frac
            area, _ = _mesh.section_area(mesh, point, normal)
            if area <= 1e-6:
                continue
            # skip planes grazing a face: area must be stable under a small shift
            shifts = [_mesh.section_area(mesh, point + normal * d, normal)[0] for d in (-0.1, 0.1)]
            if max(abs(s - area) for s in shifts) > 0.5 * SECTION_TOL_REL * area:
                continue
            out.append(
                {
                    "id": f"{name}{found + 1}",
                    "point": _r(point),
                    "normal": _r(normal, 6),
                    "area_mm2": round(area, 3),
                    "tol_rel": SECTION_TOL_REL,
                }
            )
            found += 1
            if found == 2:
                break
    return out
