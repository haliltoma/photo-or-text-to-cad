"""Sample part: tessellated in the core (build123d/OCCT), exported as GLB via trimesh."""

import io
import math
import threading

BOX_X, BOX_Y, BOX_Z = 40.0, 30.0, 10.0
HOLE_RADIUS = 5.0
EXPECTED_VOLUME = BOX_X * BOX_Y * BOX_Z - math.pi * HOLE_RADIUS**2 * BOX_Z

_lock = threading.Lock()
_cached: bytes | None = None


def _build_glb() -> bytes:
    # Heavy imports stay local so the daemon starts (and prints its handshake) fast.
    import trimesh
    from build123d import Box, Cylinder

    part = Box(BOX_X, BOX_Y, BOX_Z) - Cylinder(HOLE_RADIUS, BOX_Z)
    vertices, triangles = part.tessellate(tolerance=0.01, angular_tolerance=0.1)
    mesh = trimesh.Trimesh(
        vertices=[(v.X, v.Y, v.Z) for v in vertices],
        faces=triangles,
        process=True,  # merge duplicate vertices so the mesh is watertight
    )
    buf = io.BytesIO()
    mesh.export(buf, file_type="glb")
    return buf.getvalue()


def get_glb() -> bytes:
    """Blocking and cached; call from a worker thread."""
    global _cached
    with _lock:
        if _cached is None:
            _cached = _build_glb()
        return _cached
