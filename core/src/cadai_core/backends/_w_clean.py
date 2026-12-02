"""Worker task ``clean_mesh``: make the exported STL and GLB the file that is delivered.

Runs inside the sandbox, after the analysis worker wrote ``model.stl`` / ``model.glb``.
The mesher leaves zero-area triangles (a sphere pole is the classic case). They carry no
volume, but they make the file open for any strict reader. This task

* drops zero-area triangles, merges coincident vertices, drops unused vertices;
* rewrites the STL in place and rebuilds the GLB from the cleaned triangles;
* tests the cleaned mesh strictly: watertight, consistent winding, positive volume and a
  body count equal to the solid count of the B-rep.

The report goes back in ``result.json``; the parent writes it next to the files.
"""

from __future__ import annotations

import numpy as np

MERGE_TOL_MM = 1e-5
#: A triangle whose area is below this fraction of (model diagonal)^2 is a sliver of nothing.
AREA_REL = 1e-13
AREA_ABS = 1e-10


def clean_triangles(tri: np.ndarray) -> tuple[np.ndarray, np.ndarray, dict]:
    """``(vertices, faces, counts)`` of a triangle soup after the cleanup."""
    tri = np.asarray(tri, dtype=np.float64).reshape(-1, 3, 3)
    total = len(tri)
    diag2 = float(np.sum(np.ptp(tri.reshape(-1, 3), axis=0) ** 2)) if total else 0.0
    area = 0.5 * np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
    keep = area > max(AREA_ABS, AREA_REL * diag2)
    dropped = int((~keep).sum())
    tri = tri[keep]
    flat = tri.reshape(-1, 3)
    key = np.round(flat / MERGE_TOL_MM).astype(np.int64)
    _, first, inverse = np.unique(key, axis=0, return_index=True, return_inverse=True)
    merged = int(len(flat) - len(first))
    faces = inverse.reshape(-1, 3)
    # merging can collapse a triangle onto an edge: drop those as well
    ok = (faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])
    dropped += int((~ok).sum())
    faces = faces[ok]
    used = np.unique(faces)
    remap = np.full(len(first), -1, dtype=np.int64)
    remap[used] = np.arange(len(used))
    unused = int(len(first) - len(used))
    vertices = flat[first][used]
    counts = {
        "triangles_in": total,
        "triangles_out": len(faces),
        "degenerate_dropped": dropped,
        "vertices_merged": merged,
        "vertices_unused_dropped": unused,
    }
    return vertices, remap[faces], counts


def run(job: dict) -> dict:
    import trimesh

    stl_path, glb_path = job["stl_path"], job["glb_path"]
    expected_bodies = int(job["expected_bodies"])
    raw = trimesh.load(stl_path, process=False, force="mesh")
    if not isinstance(raw, trimesh.Trimesh) or len(raw.faces) == 0:
        raise ValueError("STL contains no triangles")
    vertices, faces, counts = clean_triangles(raw.triangles)
    if len(faces) == 0:
        raise ValueError("nothing is left of the STL after the cleanup")
    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    mesh.export(stl_path, file_type="stl")
    # the file that ships is the one that is tested: read it back
    back = trimesh.load(stl_path, process=False, force="mesh")
    again, back_faces, _ = clean_triangles(back.triangles)
    strict = trimesh.Trimesh(vertices=again, faces=back_faces, process=False)
    watertight = bool(strict.is_watertight)
    winding = bool(strict.is_winding_consistent)
    volume = float(strict.volume) if watertight else 0.0
    bodies = len(strict.split(only_watertight=False))
    tri = strict.triangles.reshape(-1, 3)  # unmerged triangles keep hard edges flat-shaded
    flat = trimesh.Trimesh(vertices=tri, faces=np.arange(len(tri)).reshape(-1, 3), process=False)
    flat.export(glb_path, file_type="glb")
    return {
        "ok": True,
        "mesh": {
            **counts,
            "watertight": watertight,
            "winding_consistent": winding,
            "volume_mm3": volume,
            "bodies": bodies,
            "expected_bodies": expected_bodies,
            "strict": bool(watertight and winding and volume > 0 and bodies == expected_bodies),
        },
    }
