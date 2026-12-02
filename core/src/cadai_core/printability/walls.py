"""Wall thickness and small-feature scan: short inward rays from seeded surface samples.

Method: ``n`` points are sampled on the surface (area weighted, fixed seed, so two runs give the
same report). From each point a ray goes straight into the material along the inverse face
normal, but only up to the "thin" limit (2 line widths): a hit within that length is the
thickness at the point, no hit means "thick enough". Short rays make this fast (a long ray
through a big part is ~100x slower with trimesh's pure-Python ray tester): triangles are looked
up with the mesh's R-tree on the ray's bounding box and tested with Moller-Trumbore.

* a hit counts as a wall only if the opposite face is roughly parallel (normals within
  ``wall_tip_angle_deg`` of anti-parallel); sharper wedge tips are not walls (a chamfered edge
  is thin only in the last fraction of a millimetre and slicers absorb it);
* a thin point is "rod-like" (a pin or thin ridge, SMALL_FEATURE) when two short rays from the
  middle of the wall, along the surface tangents, also find thin material in a second direction.

Accuracy: thickness is exact for parallel walls (error below the 1e-4 mm ray offset); clusters
with fewer than three samples are ignored, so a thin patch smaller than about three sample
spacings can be missed (see ``WallScan.spacing``).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import trimesh

from cadai_core.printability._geom import Pose
from cadai_core.printability.thresholds import THRESHOLDS

SEED = 0
MIN_SAMPLES = 4000
MAX_SAMPLES = 20000
TARGET_SPACING_MM = 1.0
RAY_OFFSET = 1e-4


@dataclass
class WallScan:
    n: int
    spacing: float
    area_per_sample: float
    limit_mm: float  # rays are this long: thicker material reports no hit
    pts: np.ndarray  # (n, 3)
    thick: np.ndarray  # (n,) inf where no wall within the limit
    parallel: np.ndarray  # bool: opposite face is roughly parallel
    rod: np.ndarray  # bool: also thin in a tangent direction


def short_hits(
    mesh: trimesh.Trimesh,
    origins: np.ndarray,
    dirs: np.ndarray,
    length: float,
    skip_face: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """First hit (distance, face) of segments origin -> origin + dir*length; inf / -1 for none."""
    n = len(origins)
    dist = np.full(n, np.inf)
    face = np.full(n, -1)
    if n == 0:
        return dist, face
    tree = mesh.triangles_tree
    ends = origins + dirs * length
    lo = np.minimum(origins, ends) - 1e-6
    hi = np.maximum(origins, ends) + 1e-6
    ri: list[np.ndarray] = []
    ti: list[np.ndarray] = []
    for i in range(n):
        c = np.fromiter(tree.intersection(np.r_[lo[i], hi[i]]), dtype=np.int64)
        if skip_face is not None and len(c):
            c = c[c != skip_face[i]]
        if len(c):
            ri.append(np.full(len(c), i))
            ti.append(c)
    if not ri:
        return dist, face
    r = np.concatenate(ri)
    t = np.concatenate(ti)
    tri = mesh.triangles[t]
    o, d = origins[r], dirs[r]
    e1, e2 = tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
    p = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, p)
    ok = np.abs(det) > 1e-12
    inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    s = o - tri[:, 0]
    u = np.einsum("ij,ij->i", s, p) * inv
    q = np.cross(s, e1)
    v = np.einsum("ij,ij->i", d, q) * inv
    tt = np.einsum("ij,ij->i", e2, q) * inv
    hit = ok & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (tt > 1e-7) & (tt <= length)
    r, t, tt = r[hit], t[hit], tt[hit]
    if len(r) == 0:
        return dist, face
    order = np.lexsort((tt, r))
    r, t, tt = r[order], t[order], tt[order]
    first = np.r_[True, r[1:] != r[:-1]]
    dist[r[first]] = tt[first]
    face[r[first]] = t[first]
    return dist, face


def sample_count(area: float) -> int:
    return int(np.clip(area / TARGET_SPACING_MM**2, MIN_SAMPLES, MAX_SAMPLES))


def scan_walls(pose: Pose, line_width_mm: float, seed: int = SEED) -> WallScan:
    mesh = pose.mesh
    area = pose.model.surface_area
    n = sample_count(area)
    pts, fi = trimesh.sample.sample_surface(mesh, n, seed=seed)
    pts = np.asarray(pts, float)
    normals = np.asarray(mesh.face_normals, float)[fi]
    limit = THRESHOLDS["thin_wall_warning_lines"].value * line_width_mm
    d = -normals
    dist, hit_face = short_hits(mesh, pts + d * RAY_OFFSET, d, limit, fi)
    thick = np.where(np.isfinite(dist), dist + RAY_OFFSET, np.inf)
    hn = np.asarray(mesh.face_normals, float)[np.maximum(hit_face, 0)]
    cos_tip = np.cos(np.radians(THRESHOLDS["wall_tip_angle_deg"].value))
    parallel = np.isfinite(thick) & (np.einsum("ij,ij->i", normals, hn) < -cos_tip)
    rod = np.zeros(n, bool)
    idx = np.flatnonzero(parallel)
    if len(idx):
        mid = pts[idx] + d[idx] * (thick[idx, None] / 2)
        ref = np.where(np.abs(normals[idx, 2:3]) < 0.9, [[0.0, 0.0, 1.0]], [[1.0, 0.0, 0.0]])
        e1 = np.cross(normals[idx], ref)
        e1 /= np.linalg.norm(e1, axis=1, keepdims=True)
        e2 = np.cross(normals[idx], e1)
        thin_t = np.zeros(len(idx), bool)
        for e in (e1, e2):
            f, _ = short_hits(mesh, mid, e, limit)
            b, _ = short_hits(mesh, mid, -e, limit)
            thin_t |= np.isfinite(f) & np.isfinite(b) & (f + b < limit)
        rod[idx] = thin_t
    return WallScan(n, float(np.sqrt(area / n)), area / n, limit, pts, thick, parallel, rod)
