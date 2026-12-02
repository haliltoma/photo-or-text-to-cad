"""Printability-oriented measurements for a triangle mesh (trimesh)."""
from __future__ import annotations

import numpy as np
import trimesh


def mesh_metrics(mesh: trimesh.Trimesh) -> dict:
    faces = np.asarray(mesh.faces)
    # Edge incidence: boundary edges (1 face) and non-manifold edges (>2 faces).
    edges = np.sort(mesh.edges, axis=1)
    _, counts = np.unique(edges, axis=0, return_counts=True)
    boundary_edges = int((counts == 1).sum())
    nonmanifold_edges = int((counts > 2).sum())

    comps = trimesh.graph.connected_components(mesh.face_adjacency, nodes=np.arange(len(faces)))
    comp_sizes = sorted((len(c) for c in comps), reverse=True)

    ext = np.asarray(mesh.extents, dtype=float)
    lo, hi = float(ext.min()), float(ext.max())
    ratios = {
        "extents_xyz": [round(float(e), 5) for e in ext],
        "max_over_min": round(hi / lo, 4) if lo > 0 else None,
        "x_over_y": round(float(ext[0] / ext[1]), 4) if ext[1] > 0 else None,
        "z_over_y": round(float(ext[2] / ext[1]), 4) if ext[1] > 0 else None,
        "x_over_z": round(float(ext[0] / ext[2]), 4) if ext[2] > 0 else None,
    }
    watertight = bool(mesh.is_watertight)
    return {
        "vertices": int(len(mesh.vertices)),
        "triangles": int(len(faces)),
        "watertight": watertight,
        "winding_consistent": bool(mesh.is_winding_consistent),
        "is_volume": bool(mesh.is_volume),
        "euler_number": int(mesh.euler_number),
        "boundary_edges": boundary_edges,
        "nonmanifold_edges": nonmanifold_edges,
        "degenerate_faces": int((mesh.area_faces < 1e-14).sum()),
        "connected_components": int(len(comp_sizes)),
        "largest_component_face_fraction": round(comp_sizes[0] / len(faces), 4) if comp_sizes else None,
        "components_under_1pct_faces": int(sum(1 for s in comp_sizes if s < 0.01 * len(faces))),
        "volume_units3": round(float(mesh.volume), 5) if watertight else None,
        "surface_area_units2": round(float(mesh.area), 5),
        "bbox_aspect": ratios,
        "units_note": "model-space units (about [-1,1]); real-world scale unknown (scaleIsEstimated)",
    }
