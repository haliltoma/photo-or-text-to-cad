"""The rasteriser's path for huge triangles (long thin strips of a tessellated tube) must give
exactly the pixels a test of the whole bounding box gives, and must not be slow."""

from __future__ import annotations

import time

import numpy as np

from cadai_core.backends import _w_render as R


def reference(xy, depth, tris, w, h):
    """Brute force: every pixel centre against every triangle."""
    tid = np.full((h, w), -1, np.int32)
    zb = np.full((h, w), np.inf)
    ys, xs = np.mgrid[0:h, 0:w]
    px, py = xs + 0.5, ys + 0.5
    for t, (i, j, k) in enumerate(tris):
        (ax, ay), (bx, by), (cx, cy) = xy[i], xy[j], xy[k]
        det = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(det) <= 1e-12:
            continue
        l1 = ((by - cy) * (px - cx) + (cx - bx) * (py - cy)) / det
        l2 = ((cy - ay) * (px - cx) + (ax - cx) * (py - cy)) / det
        l3 = 1 - l1 - l2
        inside = (l1 >= -1e-7) & (l2 >= -1e-7) & (l3 >= -1e-7)
        z = l1 * depth[i] + l2 * depth[j] + l3 * depth[k]
        better = inside & (z < zb - 1e-9)
        tid[better] = t
        zb[better] = z[better]
    return tid, zb


def strips(n: int, size: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``n`` long thin diagonal triangles across the image (bounding box larger than 256 px,
    area tiny), over a few ordinary ones, at different depths."""
    rng = np.random.default_rng(7)
    pts, tris = [], []
    for t in range(n):
        x0, y0 = rng.uniform(0, size, 2)
        angle = rng.uniform(0, np.pi)
        length = rng.uniform(300, size * 1.2)
        d = np.array([np.cos(angle), np.sin(angle)]) * length
        w = rng.uniform(0.3, 2.5) * np.array([-np.sin(angle), np.cos(angle)])
        base = np.array([x0, y0])
        pts += [base, base + d, base + d + w]
        tris.append((3 * t, 3 * t + 1, 3 * t + 2))
    xy = np.array(pts)
    depth = rng.uniform(0, 10, len(xy))
    return xy, depth, np.array(tris, np.int64)


def test_huge_thin_triangles_give_the_same_pixels_as_testing_the_whole_box() -> None:
    size = 340
    xy, depth, tris = strips(40, size)
    got_id, got_z = R._raster(xy, depth, tris, size, size)
    ref_id, ref_z = reference(xy, depth, tris, size, size)
    assert (got_id >= 0).sum() > 500
    assert np.array_equal(got_id, ref_id)
    assert np.allclose(
        np.where(np.isfinite(ref_z), got_z, 0), np.where(np.isfinite(ref_z), ref_z, 0)
    )


def test_thousands_of_huge_triangles_stay_fast() -> None:
    size = 1092
    xy, depth, tris = strips(2500, size)
    start = time.monotonic()
    ids, _ = R._raster(xy, depth, tris, size, size)
    took = time.monotonic() - start
    assert (ids >= 0).sum() > 1000
    assert took < 15, took  # the bounding-box path needed minutes for this
