"""Compact data for the UI heat map. Data only: drawing is the UI's job.

``overhang_faces`` gives a per-face overhang angle (one byte per face, zlib + base64) and the
indices of the faces that need support; ``thin_wall_regions`` gives thin-wall clusters and the
thin sample points. Face indices are in the STL file's own face order (zero-area triangles that
the analysis drops keep angle 0 and are never flagged).
"""

from __future__ import annotations

import base64
import zlib
from pathlib import Path

import numpy as np
import trimesh

from cadai_core.backends.api import PrinterLimits
from cadai_core.printability import findings as fd
from cadai_core.printability import orient as O
from cadai_core.printability._geom import (
    Model,
    file_face_index,
    load_model,
    make_pose,
    rotation_from_rpy,
)
from cadai_core.printability.thresholds import THRESHOLDS
from cadai_core.printing import Calibration, Orientation

MAX_FLAGGED_INDICES = 20000
MAX_POINTS = 1500
ANGLE_FULL_SCALE_DEG = 90.0


def _model(mesh: Path | str | trimesh.Trimesh) -> tuple[Model, np.ndarray | None, int]:
    if isinstance(mesh, trimesh.Trimesh):
        return Model(mesh, 0), None, len(mesh.faces)
    keep, total = file_face_index(mesh)
    return load_model(mesh), keep, total


def _limits(layer_height_mm: float) -> PrinterLimits:
    big = 1e9  # the heat map does not depend on the bed
    return PrinterLimits(
        build_volume_mm=(big, big, big),
        nozzle_diameter_mm=0.4,
        line_width_mm=0.45,
        layer_height_mm=layer_height_mm,
        bed_type="",
    )


def overhang_faces(
    mesh: Path | str | trimesh.Trimesh,
    orientation: Orientation,
    calibration: Calibration,
    *,
    layer_height_mm: float = 0.2,
) -> dict:
    """Overhang data for painting the model in ``orientation``.

    * ``angles_u8_zlib_b64``: zlib-compressed bytes, one per file face: overhang angle from
      vertical times 255/90 for downward faces, 0 for others; ``angle_deg = byte * 90 / 255``;
    * ``flagged``: indices of faces that need support (steeper than the calibration limit,
      off the bed, not a short bridge): the same faces the OVERHANG finding measures.
    """
    model, orig, n_file = _model(mesh)
    a = O.analyse_pose(
        model,
        rotation_from_rpy(orientation.rpy_deg),
        orientation.label,
        _limits(layer_height_mm),
        calibration,
        O.LoadAxes(),
        fine=True,
    )
    nz = a.pose.normals[:, 2]
    angle = np.where(nz < 0, np.degrees(np.arcsin(np.clip(-nz, 0, 1))), 0.0)
    angle = np.where(a.pose.bed_faces, 0.0, angle)
    q = np.round(angle * 255.0 / ANGLE_FULL_SCALE_DEG).astype(np.uint8)
    flagged = np.flatnonzero(a.over_face)
    if orig is not None:
        full = np.zeros(n_file, np.uint8)
        full[orig] = q
        q, flagged = full, orig[flagged]
    truncated = len(flagged) > MAX_FLAGGED_INDICES
    return {
        "schema_version": 1,
        "face_count": len(q),
        "face_order": "file",
        "max_overhang_deg": calibration.max_overhang_deg,
        "angle_scale_deg": ANGLE_FULL_SCALE_DEG / 255.0,
        "angles_u8_zlib_b64": base64.b64encode(zlib.compress(q.tobytes(), 9)).decode("ascii"),
        "flagged_count": len(flagged),
        "flagged_area_mm2": round(a.overhang_area, 2),
        "flagged": [int(i) for i in flagged[:MAX_FLAGGED_INDICES]],
        "flagged_truncated": truncated,
        "method": "yüz normali; tablaya değen yüzler ve kısa köprüler hariç",
    }


def thin_wall_regions(
    mesh: Path | str | trimesh.Trimesh,
    limits: PrinterLimits,
    orientation: Orientation | None = None,
) -> dict:
    """Thin-wall clusters and thin sample points (model coordinates of ``orientation``)."""
    model, _, _ = _model(mesh)
    rot = rotation_from_rpy(orientation.rpy_deg if orientation else (0, 0, 0))
    pose = make_pose(model, rot)
    res = fd.check_walls(pose, limits)
    w = limits.line_width_mm
    thin = np.flatnonzero(res.wall_mask | res.rod_mask)
    thin = thin[np.argsort(res.scan.thick[thin])][:MAX_POINTS]
    return {
        "schema_version": 1,
        "blocking_below_mm": round(THRESHOLDS["thin_wall_blocking_lines"].value * w, 3),
        "warning_below_mm": round(THRESHOLDS["thin_wall_warning_lines"].value * w, 3),
        "sample_spacing_mm": round(res.scan.spacing, 3),
        "regions": [
            {
                "kind": kind,
                "thickness_mm": round(t, 3),
                "center": list(r.center),
                "size": list(r.size),
                "area_mm2": r.measure,
            }
            for kind, t, r in res.clusters
        ],
        "points": [
            [*(round(float(c), 2) for c in res.scan.pts[i]), round(float(res.scan.thick[i]), 3)]
            for i in thin
        ],
        "points_truncated": bool(len(np.flatnonzero(res.wall_mask | res.rod_mask)) > MAX_POINTS),
        "method": "yüzeyden içe kısa ışın örneklemesi (tohum 0)",
    }
