"""Mesh loading, rigid orientation and region clustering shared by the printability checks.

Orientation convention (the contract in ``printing.py`` leaves it open, so it is fixed here):
``rpy_deg`` = (roll, pitch, yaw) as extrinsic rotations about the model's X, Y, Z axes,
``R = Rz(yaw) @ Ry(pitch) @ Rx(roll)`` applied about the model origin; the rotated part is then
moved along Z so its lowest point is at Z=0 (X and Y are not shifted).
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import numpy as np
import trimesh
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial.transform import Rotation

from cadai_core.printing import Region, Vec3
from cadai_core.verify._mesh import DEGENERATE_AREA_MM2, load_clean

Z_UP = np.array([0.0, 0.0, 1.0])
BED_TOL_MM = 0.05  # a face whose vertices are all this close to Z=0 lies on the bed


def rotation_from_rpy(rpy_deg) -> np.ndarray:
    return Rotation.from_euler("xyz", np.asarray(rpy_deg, float), degrees=True).as_matrix()


def rpy_from_rotation(r: np.ndarray) -> Vec3:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # gimbal lock: the angles still reproduce ``r``
        a = Rotation.from_matrix(r).as_euler("xyz", degrees=True)
    a = np.where(np.abs(a) < 1e-9, 0.0, a)
    return (round(float(a[0]), 4), round(float(a[1]), 4), round(float(a[2]), 4))


def rotation_taking(direction, target) -> np.ndarray:
    """Smallest rotation that turns unit vector ``direction`` into ``target``."""
    a = np.asarray(direction, float)
    b = np.asarray(target, float)
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
    v = np.cross(a, b)
    s = float(np.linalg.norm(v))
    c = float(a @ b)
    if s < 1e-12:
        if c > 0:
            return np.eye(3)
        # antiparallel: 180 degrees about any axis perpendicular to ``a``
        axis = np.cross(a, [1.0, 0.0, 0.0])
        if np.linalg.norm(axis) < 1e-6:
            axis = np.cross(a, [0.0, 1.0, 0.0])
        return Rotation.from_rotvec(np.pi * axis / np.linalg.norm(axis)).as_matrix()
    return Rotation.from_rotvec(v / s * np.arctan2(s, c)).as_matrix()


def yaw_matrix(deg: float) -> np.ndarray:
    return Rotation.from_euler("z", deg, degrees=True).as_matrix()


@dataclass
class Model:
    """The cleaned mesh plus orientation-independent facts, computed once."""

    mesh: trimesh.Trimesh
    degenerate_removed: int

    @cached_property
    def vertices(self) -> np.ndarray:
        return np.asarray(self.mesh.vertices, float)

    @cached_property
    def faces(self) -> np.ndarray:
        return np.asarray(self.mesh.faces)

    @cached_property
    def normals(self) -> np.ndarray:
        return np.asarray(self.mesh.face_normals, float)

    @cached_property
    def areas(self) -> np.ndarray:
        return np.asarray(self.mesh.area_faces, float)

    @cached_property
    def volume(self) -> float:
        return float(abs(self.mesh.volume))

    @cached_property
    def com(self) -> np.ndarray:
        return np.asarray(self.mesh.center_mass, float)

    @cached_property
    def surface_area(self) -> float:
        return float(self.areas.sum())

    @cached_property
    def adjacency(self) -> np.ndarray:
        return np.asarray(self.mesh.face_adjacency)

    @cached_property
    def hull(self) -> trimesh.Trimesh:
        return self.mesh.convex_hull


class MeshProblem(Exception):
    """The file cannot be analysed; ``args[0]`` is a Turkish reason."""


def load_model(path: Path | str) -> Model:
    cm = load_clean(Path(path))
    if cm.mesh is None:
        raise MeshProblem(f"Dosya okunamadı: {cm.error}")
    if not cm.watertight:
        raise MeshProblem(
            f"Mesh su geçirmez değil ({cm.open_edges} açık kenar); basılabilirlik ölçülemez"
        )
    if not cm.consistent:
        raise MeshProblem("Mesh yüzlerinin yönü tutarsız; basılabilirlik ölçülemez")
    if not cm.positive_volume:
        raise MeshProblem("Mesh hacmi sıfır; basılabilirlik ölçülemez")
    return Model(cm.mesh, cm.degenerate_removed)


def file_face_index(path: Path | str) -> tuple[np.ndarray, int]:
    """(indices in the file's own face order of the faces ``load_model`` kept, file face count)."""
    raw = trimesh.load(str(path), force="mesh", process=False)
    raw.merge_vertices()
    return np.flatnonzero(raw.area_faces > DEGENERATE_AREA_MM2), len(raw.faces)


@dataclass
class Pose:
    """A model in one orientation: rotated vertices (Z>=0) and normals."""

    model: Model
    rot: np.ndarray
    verts: np.ndarray
    normals: np.ndarray
    com: np.ndarray

    @property
    def size(self) -> np.ndarray:
        return self.verts.max(axis=0) - self.verts.min(axis=0)

    @cached_property
    def tri(self) -> np.ndarray:
        return self.verts[self.model.faces]

    @cached_property
    def centroids(self) -> np.ndarray:
        return self.tri.mean(axis=1)

    @cached_property
    def bed_faces(self) -> np.ndarray:
        return self.tri[:, :, 2].max(axis=1) <= BED_TOL_MM

    @cached_property
    def mesh(self) -> trimesh.Trimesh:
        return trimesh.Trimesh(self.verts, self.model.faces, process=False)


def make_pose(model: Model, rot: np.ndarray) -> Pose:
    v = model.vertices @ rot.T
    dz = v[:, 2].min()
    v = v - np.array([0.0, 0.0, dz])
    return Pose(model, rot, v, model.normals @ rot.T, model.com @ rot.T - np.array([0, 0, dz]))


# --------------------------------------------------------------------------- regions


def make_regions(
    lo: np.ndarray,
    hi: np.ndarray,
    measure: np.ndarray,
    unit: str,
    gap: float,
    limit: int = 8,
) -> tuple[Region, ...]:
    """Cluster boxes that are closer than ``gap`` and report the largest ``limit`` clusters.

    ``lo``/``hi``: (n, 3) corners of the pieces; ``measure``: area (mm2) or length (mm) of each.
    At most the 2000 largest pieces are clustered (the rest only matter in totals).
    """
    if len(lo) == 0:
        return ()
    if len(lo) > 2000:
        keep = np.argsort(-measure)[:2000]
        lo, hi, measure = lo[keep], hi[keep], measure[keep]
    lab = cluster_labels(lo, hi, gap)
    out = [
        box_region(lo[lab == k], hi[lab == k], float(measure[lab == k].sum()), unit)
        for k in np.unique(lab)
    ]
    out.sort(key=lambda r: -(r.measure or 0.0))
    return tuple(out[:limit])


def cluster_labels(lo: np.ndarray, hi: np.ndarray, gap: float) -> np.ndarray:
    """Connected-component label per box; boxes closer than ``gap`` (mm) are connected."""
    close = np.all(
        (lo[:, None, :] <= hi[None, :, :] + gap) & (hi[:, None, :] + gap >= lo[None, :, :]),
        axis=2,
    )
    return connected_components(csr_matrix(close), directed=False)[1]


def box_region(lo: np.ndarray, hi: np.ndarray, measure: float, unit: str) -> Region:
    """One region around the boxes ``lo``/``hi`` (n, 3)."""
    a, b = np.min(lo, axis=0), np.max(hi, axis=0)
    return Region(
        center=tuple(round(float(x), 3) for x in (a + b) / 2),  # type: ignore[arg-type]
        size=tuple(round(float(x), 3) for x in (b - a)),  # type: ignore[arg-type]
        measure=round(float(measure), 3),
        measure_unit=unit,
    )


def face_components(model: Model, selected: np.ndarray) -> np.ndarray:
    """Component label per selected face (connected through shared edges), -1 elsewhere."""
    lab = np.full(len(selected), -1)
    idx = np.flatnonzero(selected)
    if len(idx) == 0:
        return lab
    adj = model.adjacency
    both = selected[adj[:, 0]] & selected[adj[:, 1]]
    remap = np.full(len(selected), -1)
    remap[idx] = np.arange(len(idx))
    e = adj[both]
    g = csr_matrix((np.ones(len(e)), (remap[e[:, 0]], remap[e[:, 1]])), shape=(len(idx), len(idx)))
    _, comp = connected_components(g, directed=False)
    lab[idx] = comp
    return lab


def face_regions(
    pose: Pose, selected: np.ndarray, gap: float, limit: int = 8
) -> tuple[Region, ...]:
    """Regions of a face selection: edge-connected patches, then close patches merged."""
    lab = face_components(pose.model, selected)
    idx = np.flatnonzero(selected)
    if len(idx) == 0:
        return ()
    comp = lab[idx]
    ncomp = int(comp.max()) + 1
    tri = pose.tri[idx]
    lo = np.full((ncomp, 3), np.inf)
    hi = np.full((ncomp, 3), -np.inf)
    for d in range(3):
        np.minimum.at(lo[:, d], comp, tri[:, :, d].min(axis=1))
        np.maximum.at(hi[:, d], comp, tri[:, :, d].max(axis=1))
    area = np.bincount(comp, weights=pose.model.areas[idx], minlength=ncomp)
    return make_regions(lo, hi, area, "mm2", gap, limit)
