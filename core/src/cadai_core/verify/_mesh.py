"""Mesh measurements for the numeric verifier: independent of the CAD kernel.

Everything here works on a cleaned ``trimesh.Trimesh`` (see ``load_clean``). Ray queries use
a few fixed oblique directions or jittered parallel rays so one ray never rides a mesh edge.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

import numpy as np
import trimesh

#: Triangles with less area than this (mm^2) are degenerate (e.g. a sphere pole).
DEGENERATE_AREA_MM2 = 1e-8
RAY_JITTER_MM = 0.02
_VOTE_DIRS = np.array([[1.0, 0.37, 0.21], [-0.31, 1.0, 0.55], [0.45, -0.62, 1.0]])
_VOTE_DIRS = _VOTE_DIRS / np.linalg.norm(_VOTE_DIRS, axis=1, keepdims=True)


def unit(v) -> np.ndarray:
    a = np.asarray(v, dtype=float)
    n = float(np.linalg.norm(a))
    return a / n if n > 0 else a


@dataclass
class CleanMesh:
    mesh: trimesh.Trimesh | None
    error: str | None  # file could not be read
    degenerate_removed: int = 0
    watertight: bool = False
    open_edges: int = 0
    consistent: bool = True
    positive_volume: bool = False

    @property
    def usable(self) -> bool:
        return (
            self.mesh is not None and self.watertight and self.consistent and self.positive_volume
        )


def load_clean(path: Path) -> CleanMesh:
    """Load, drop zero-area triangles, merge coincident vertices, then test closure."""
    try:
        m = trimesh.load(str(path), force="mesh", process=False)
        if not isinstance(m, trimesh.Trimesh) or len(m.faces) == 0:
            raise ValueError("dosyada üçgen yok")
    except Exception as exc:  # noqa: BLE001 - any loader failure means 'unreadable mesh'
        return CleanMesh(None, str(exc)[:120] or type(exc).__name__)
    m.merge_vertices()
    keep = m.area_faces > DEGENERATE_AREA_MM2
    removed = int((~keep).sum())
    if removed:
        m.update_faces(keep)
    m.remove_unreferenced_vertices()
    if len(m.faces) == 0:
        return CleanMesh(None, "dosyada üçgen yok")
    watertight = bool(m.is_watertight)
    consistent = bool(m.is_winding_consistent)
    open_edges = 0
    if not watertight:
        open_edges = len(trimesh.grouping.group_rows(m.edges_sorted, require_count=1))
    positive = False
    if watertight and consistent:
        if m.volume < 0:  # globally inverted normals are not a design error
            m.invert()
        positive = bool(m.volume > 0)
    return CleanMesh(m, None, removed, watertight, open_edges, consistent, positive)


# ------------------------------------------------------------------ rays


def _unique_hit_counts(ridx: np.ndarray, dist: np.ndarray, n_rays: int) -> list[np.ndarray]:
    """Per ray: sorted hit distances with shared-edge double hits merged."""
    out: list[np.ndarray] = [np.empty(0) for _ in range(n_rays)]
    if len(ridx) == 0:
        return out
    order = np.lexsort((dist, ridx))
    ridx, dist = ridx[order], dist[order]
    bounds = np.flatnonzero(np.r_[True, np.diff(ridx) != 0, True])
    for a, b in pairwise(bounds):
        d = dist[a:b]
        d = d[np.r_[True, np.diff(d) > 1e-6]]
        out[ridx[a]] = d
    return out


def ray_hits(mesh: trimesh.Trimesh, origins: np.ndarray, dirs: np.ndarray) -> list[np.ndarray]:
    origins = np.asarray(origins, float).reshape(-1, 3)
    dirs = np.asarray(dirs, float).reshape(-1, 3)
    locs, ridx, _ = mesh.ray.intersects_location(origins, dirs, multiple_hits=True)
    dist = np.einsum("ij,ij->i", locs - origins[ridx], dirs[ridx]) if len(ridx) else np.empty(0)
    return _unique_hit_counts(ridx, dist, len(origins))


def points_inside(mesh: trimesh.Trimesh, pts) -> np.ndarray:
    """Point-in-solid by majority vote of three oblique rays (parity of surface crossings)."""
    pts = np.asarray(pts, float).reshape(-1, 3)
    if len(pts) == 0:
        return np.zeros(0, bool)
    origins = np.repeat(pts, 3, axis=0)
    dirs = np.tile(_VOTE_DIRS, (len(pts), 1))
    hits = ray_hits(mesh, origins, dirs)
    odd = np.array([len(h) % 2 == 1 for h in hits]).reshape(-1, 3)
    return odd.sum(axis=1) >= 2


def surface_distance(mesh: trimesh.Trimesh, pts) -> np.ndarray:
    pts = np.asarray(pts, float).reshape(-1, 3)
    if len(pts) == 0:
        return np.zeros(0)
    _, dist, _ = trimesh.proximity.closest_point(mesh, pts)
    return np.asarray(dist)


def crossings(mesh: trimesh.Trimesh, origin, direction) -> np.ndarray | None:
    """Distances along a ray where it crosses the surface (median of five jittered rays).

    None when the five rays disagree on the number of crossings and no majority exists
    (an edge hit that cannot be resolved).
    """
    d = unit(direction)
    ref = np.array([0.0, 0.0, 1.0]) if abs(d[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    e1 = unit(np.cross(d, ref))
    e2 = np.cross(d, e1)
    offs = [0 * e1, e1, -e1, e2, -e2]
    o = np.asarray(origin, float)
    hits = ray_hits(mesh, np.array([o + RAY_JITTER_MM * k for k in offs]), np.tile(d, (5, 1)))
    counts = [len(h) for h in hits]
    best = max(set(counts), key=lambda c: (counts.count(c), -c))
    if counts.count(best) < 3:
        return None
    same = np.array([h for h in hits if len(h) == best])
    return np.median(same, axis=0) if best else np.empty(0)


# ------------------------------------------------------------------ sections


def plane_basis(normal) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    n = unit(normal)
    ref = np.array([0.0, 0.0, 1.0]) if abs(n[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    u = unit(np.cross(ref, n))
    return n, u, np.cross(n, u)


SHARP_TURN_RAD = 0.7  # a larger turn at a vertex is a real corner, not a tessellated curve


def section_area(mesh: trimesh.Trimesh, point, normal) -> tuple[float, float]:
    """Area of the cut (holes subtracted) and the tessellation uncertainty of that area.

    The area comes from oriented boundary segments (Green's theorem). The uncertainty bounds
    what a polygonal approximation of a smooth curve can lose against the true curve: per edge
    about ``L^2 * turn / 12`` (circular segment between chord and arc), summed over the edges
    whose end vertices turn gently. Fine meshes give a negligible bound, coarse ones a real one.
    """
    n, u, v = plane_basis(normal)
    o = np.asarray(point, float)
    segs, faces = trimesh.intersections.mesh_plane(mesh, n, o, return_faces=True)
    if len(segs) == 0:
        return 0.0, 0.0
    fn = mesh.face_normals[faces]
    out = fn - np.outer(fn @ n, n)
    keep = np.linalg.norm(out, axis=1) > 1e-9  # facets lying in the plane carry no boundary
    segs, out = segs[keep], out[keep]
    a3, b3 = segs[:, 0].copy(), segs[:, 1].copy()
    flip = np.einsum("ij,ij->i", b3 - a3, np.cross(n, out)) < 0
    a3[flip], b3[flip] = segs[flip, 1], segs[flip, 0]
    a = np.c_[(a3 - o) @ u, (a3 - o) @ v]
    b = np.c_[(b3 - o) @ u, (b3 - o) @ v]
    area = 0.5 * float(np.sum(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]))
    return area, _tessellation_bound(a, b)


def _tessellation_bound(a: np.ndarray, b: np.ndarray) -> float:
    """Sum of ``L^2 * mean_turn / 12`` over edges, turns taken between chained segments."""
    key = lambda p: (round(float(p[0]), 5), round(float(p[1]), 5))
    start = {key(p): i for i, p in enumerate(a)}
    d = b - a
    length = np.linalg.norm(d, axis=1)
    turn_end = np.zeros(len(a))  # turn at the end vertex of each segment
    nxt = np.full(len(a), -1)
    for i, p in enumerate(b):
        j = start.get(key(p), -1)
        nxt[i] = j
        if j >= 0 and length[i] > 1e-9 and length[j] > 1e-9:
            c = float(d[i, 0] * d[j, 1] - d[i, 1] * d[j, 0])
            t = float(np.arctan2(abs(c), d[i] @ d[j]))
            turn_end[i] = t if t < SHARP_TURN_RAD else 0.0
    turn_start = np.zeros(len(a))
    has_next = nxt >= 0
    turn_start[nxt[has_next]] = turn_end[has_next]
    return float(np.sum(length**2 * (turn_start + turn_end) / 2 / 12))


def fit_circle(xy: np.ndarray) -> tuple[np.ndarray, float, float]:
    """Algebraic (Kasa) circle fit: centre, radius, max radial residual."""
    x, y = xy[:, 0], xy[:, 1]
    A = np.c_[2 * x, 2 * y, np.ones(len(x))]
    sol, *_ = np.linalg.lstsq(A, x * x + y * y, rcond=None)
    c = sol[:2]
    r = float(np.sqrt(max(sol[2] + c @ c, 0.0)))
    res = float(np.abs(np.linalg.norm(xy - c, axis=1) - r).max())
    return c, r, res


def hole_ring(mesh: trimesh.Trimesh, centre, axis, approx_radius: float, slack: float = 0.2):
    """Circle (centre3d, radius) of the smallest closed cut loop that contains ``centre`` (or
    lies within ``slack`` mm of it) in the plane through ``centre`` normal to ``axis``; None if
    there is no such loop or it is not a circle."""
    n, u, v = plane_basis(axis)
    o = np.asarray(centre, float)
    path = mesh.section(plane_normal=n, plane_origin=o)
    if path is None:
        return None
    to_2d = np.eye(4)
    to_2d[:3, :3] = np.vstack([u, v, n])
    to_2d[:3, 3] = -np.vstack([u, v, n]) @ o
    p2, _ = path.to_2D(to_2D=to_2d, check=False)
    from shapely.geometry import Point

    probe = Point(0.0, 0.0)
    best = None
    for poly in p2.polygons_closed:
        near = poly.contains(probe) or poly.distance(probe) <= slack
        if near and (best is None or poly.area < best.area):
            best = poly
    if best is None:
        return None
    xy = np.asarray(best.exterior.coords)[:-1]
    c, r, res = fit_circle(xy)
    if r <= 0 or res > max(0.05 * r, 0.03) or r > 3 * approx_radius + 1.0:
        return None
    return o + u * c[0] + v * c[1], r


# ------------------------------------------------------------------ walls


def wall_thickness(mesh: trimesh.Trimesh, origin, direction) -> float | None:
    """Material thickness along a ray from ``origin`` (on a surface, direction into material).

    If the origin lies inside material, the thickness through that point along the line
    (forward plus backward to the surfaces). None when no material is met or the ray is
    ambiguous.
    """
    d = unit(direction)
    o = np.asarray(origin, float)
    start = o - d * 0.05
    if bool(points_inside(mesh, [start])[0]):  # origin well inside the material
        fwd = crossings(mesh, o, d)
        bwd = crossings(mesh, o, -d)
        if fwd is None or bwd is None or len(fwd) == 0 or len(bwd) == 0:
            return None
        return float(fwd[0] + bwd[0])
    c = crossings(mesh, start, d)  # origin on the surface or in air: first slab met
    if c is None or len(c) < 2:
        return None
    return float(c[1] - c[0])


def min_wall(mesh: trimesh.Trimesh, samples: int = 1200) -> float | None:
    """Approximate thinnest wall: inward rays from surface samples; the smallest value after
    dropping the lowest 0.5% (facet edges and tessellation grazing hits)."""
    pts, fi = trimesh.sample.sample_surface(mesh, samples, seed=0)
    d = -mesh.face_normals[fi]
    locs, ridx, _ = mesh.ray.intersects_location(pts + d * 1e-4, d, multiple_hits=False)
    if len(ridx) < samples // 4:
        return None
    thick = np.linalg.norm(locs - (pts + d * 1e-4)[ridx], axis=1) + 1e-4
    thick = np.sort(thick)
    drop = max(1, int(0.005 * len(thick)))
    return float(thick[drop])
