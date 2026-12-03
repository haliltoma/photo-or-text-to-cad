"""Worker task ``render``: software rasteriser (numpy + Pillow), headless, no GPU, no GL.

Orthographic z-buffer, flat shading, feature edges from the normal/depth buffers,
2x supersampling. All requested views go into ONE contact-sheet PNG.
"""

from __future__ import annotations

import math
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont

BACKGROUND = (246, 247, 249)
BASE_COLOR = np.array([150.0, 172.0, 205.0])
CAP_COLOR = np.array([232.0, 140.0, 46.0])
EDGE_COLOR = (38, 42, 51)
SS_MAX = 2  # supersampling factor for small cells
SS_PIXEL_BUDGET = 1100  # cells larger than this render without supersampling (memory)
EDGE_ANGLE_COS = math.cos(math.radians(35))

# name -> (direction from the model towards the camera, up vector)
VIEWS: dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]] = {
    "iso": ((1, -1, 0.9), (0, 0, 1)),
    "iso_back": ((-1, 1, 0.9), (0, 0, 1)),
    "front": ((0, -1, 0), (0, 0, 1)),
    "back": ((0, 1, 0), (0, 0, 1)),
    "left": ((-1, 0, 0), (0, 0, 1)),
    "right": ((1, 0, 0), (0, 0, 1)),
    "top": ((0, 0, 1), (0, 1, 0)),
    "bottom": ((0, 0, -1), (0, -1, 0)),
}


def _basis(view: str | dict) -> np.ndarray:
    """Rows: camera right, up, towards-camera (world coordinates). ``view`` is a name of
    ``VIEWS`` or a dict with ``toward`` and optionally ``up``."""
    if isinstance(view, str):
        toward, up = (np.array(v, float) for v in VIEWS[view])
    else:
        toward = np.array(view["toward"], float)
        up = np.array(view.get("up") or (0.0, 0.0, 1.0), float)
        z0 = toward / np.linalg.norm(toward)
        if np.linalg.norm(np.cross(up, z0)) < 0.1:  # looking along the up vector
            up = np.array((0.0, 1.0, 0.0))
    z = toward / np.linalg.norm(toward)
    x = np.cross(up, z)
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    return np.stack([x, y, z])


def _raster(
    xy: np.ndarray, depth: np.ndarray, tris: np.ndarray, w: int, h: int
) -> tuple[np.ndarray, np.ndarray]:
    """Return (triangle id per pixel, -1 = empty; depth per pixel, inf = empty).

    Triangles are bucketed by bounding-box size and rasterised in vectorised batches.
    """
    a, b, c = (xy[tris[:, i]] for i in range(3))
    za, zb, zc = (depth[tris[:, i]] for i in range(3))
    det = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
    ok = np.abs(det) > 1e-12
    mn = np.minimum(np.minimum(a, b), c)
    mx = np.maximum(np.maximum(a, b), c)
    x0 = np.clip(np.floor(mn[:, 0] - 0.5).astype(np.int64) + 1, 0, w)
    y0 = np.clip(np.floor(mn[:, 1] - 0.5).astype(np.int64) + 1, 0, h)
    x1 = np.clip(np.floor(mx[:, 0] - 0.5).astype(np.int64) + 1, 0, w - 1)
    y1 = np.clip(np.floor(mx[:, 1] - 0.5).astype(np.int64) + 1, 0, h - 1)
    ok &= (x1 >= x0) & (y1 >= y0)
    size = np.maximum(x1 - x0, y1 - y0) + 1

    zbuf = np.full(h * w, np.inf)
    out = np.full(h * w, -1, dtype=np.int32)

    def commit(idx: np.ndarray, z: np.ndarray, tid: np.ndarray) -> None:
        keep = z < zbuf[idx] - 1e-9
        idx, z, tid = idx[keep], z[keep], tid[keep]
        order = np.argsort(-z, kind="stable")  # far first: the nearest sample writes last
        idx, z, tid = idx[order], z[order], tid[order]
        zbuf[idx] = z
        out[idx] = tid

    def batch(t: np.ndarray, k: int, ky: int | None = None, y_off: int = 0) -> None:
        ky = k if ky is None else ky
        ox = x0[t][:, None, None] + np.arange(k)[None, None, :]
        oy = y0[t][:, None, None] + y_off + np.arange(ky)[None, :, None]
        px, py = ox + 0.5, oy + 0.5
        d = det[t][:, None, None]
        l1 = (
            (b[t, 1] - c[t, 1])[:, None, None] * (px - c[t, 0][:, None, None])
            + (c[t, 0] - b[t, 0])[:, None, None] * (py - c[t, 1][:, None, None])
        ) / d
        l2 = (
            (c[t, 1] - a[t, 1])[:, None, None] * (px - c[t, 0][:, None, None])
            + (a[t, 0] - c[t, 0])[:, None, None] * (py - c[t, 1][:, None, None])
        ) / d
        l3 = 1 - l1 - l2
        eps = -1e-7
        inside = (l1 >= eps) & (l2 >= eps) & (l3 >= eps) & (ox < w) & (oy < h)
        z = l1 * za[t][:, None, None] + l2 * zb[t][:, None, None] + l3 * zc[t][:, None, None]
        ti = np.broadcast_to(t[:, None, None], inside.shape)
        commit((oy * w + ox)[inside], z[inside], ti[inside])

    ids = np.flatnonzero(ok)
    k = 1
    while k <= 256 and ids.size:
        sel = ids[size[ids] <= k]
        ids = ids[size[ids] > k]
        chunk = max(1, 1_000_000 // (k * k))
        for s in range(0, sel.size, chunk):
            batch(sel[s : s + chunk], k)
        k *= 2
    for t in ids:  # the few huge triangles: one at a time, row by row along their own outline
        _scanline(int(t), a, b, c, za, zb, zc, det, w, h, commit)
    return out.reshape(h, w), zbuf.reshape(h, w)


def _scanline(t: int, a, b, c, za, zb, zc, det, w: int, h: int, commit) -> None:
    """One large triangle: only the pixels near its own rows' spans are tested.

    A long thin triangle (a strip of a tessellated cylinder) has a huge bounding box and almost
    no area; testing every pixel of the box would cost seconds per view on a dense model. The
    spans are widened by one pixel and every candidate still goes through the exact barycentric
    test, so the result is the same as testing the whole box."""
    pts = np.array([a[t], b[t], c[t]])
    y_lo = max(int(np.floor(pts[:, 1].min() - 0.5)), 0)
    y_hi = min(int(np.ceil(pts[:, 1].max() - 0.5)), h - 1)
    if y_hi < y_lo:
        return
    ys = np.arange(y_lo, y_hi + 1)
    yc = ys + 0.5
    xs = []
    for p, q in ((0, 1), (1, 2), (2, 0)):
        (xa, ya), (xb, yb) = pts[p], pts[q]
        if ya == yb:
            xs.append(np.full(len(ys), np.nan))
            continue
        s = (yc - ya) / (yb - ya)
        xs.append(np.where((s >= -1e-9) & (s <= 1 + 1e-9), xa + s * (xb - xa), np.nan))
    X = np.stack(xs)
    rows = ~np.isnan(X).all(axis=0)
    if not rows.any():
        # a degenerate-looking sliver exactly between pixel rows: fall back to its extreme x
        return
    X = X[:, rows]
    ys = ys[rows]
    lo = np.floor(np.nanmin(X, axis=0) - 0.5).astype(np.int64) - 1
    hi = np.ceil(np.nanmax(X, axis=0) - 0.5).astype(np.int64) + 1
    lo, hi = np.clip(lo, 0, w - 1), np.clip(hi, 0, w - 1)
    keep = hi >= lo
    lo, hi, ys = lo[keep], hi[keep], ys[keep]
    if ys.size == 0:
        return
    counts = hi - lo + 1
    total = int(counts.sum())
    starts = np.cumsum(counts) - counts
    oy = np.repeat(ys, counts)
    ox = np.repeat(lo, counts) + (np.arange(total) - np.repeat(starts, counts))
    px, py = ox + 0.5, oy + 0.5
    d = det[t]
    l1 = ((b[t, 1] - c[t, 1]) * (px - c[t, 0]) + (c[t, 0] - b[t, 0]) * (py - c[t, 1])) / d
    l2 = ((c[t, 1] - a[t, 1]) * (px - c[t, 0]) + (a[t, 0] - c[t, 0]) * (py - c[t, 1])) / d
    l3 = 1 - l1 - l2
    eps = -1e-7
    inside = (l1 >= eps) & (l2 >= eps) & (l3 >= eps)
    if not inside.any():
        return
    z = l1 * za[t] + l2 * zb[t] + l3 * zc[t]
    commit((oy * w + ox)[inside], z[inside], np.full(int(inside.sum()), t, dtype=np.int32))


def _shade(
    tri_id: np.ndarray,
    normals_cam: np.ndarray,
    is_cap: np.ndarray,
    depth_img: np.ndarray,
    depth_extent: float,
) -> np.ndarray:
    h, w = tri_id.shape
    covered = tri_id >= 0
    n = normals_cam[np.where(covered, tri_id, 0)].astype(np.float32)
    n = np.where((n[..., 2:3] < 0), -n, n)  # two-sided: open meshes stay readable
    light = np.array([-0.35, 0.55, 0.76], dtype=np.float32)
    light /= np.linalg.norm(light)
    lam = np.clip(n @ light, 0, 1)
    shade = 0.38 + 0.62 * lam
    cap_px = is_cap[np.where(covered, tri_id, 0)]
    img = np.empty((h, w, 3), dtype=np.float32)
    img[:] = BACKGROUND
    img[covered & ~cap_px] = BASE_COLOR.astype(np.float32) * shade[covered & ~cap_px][:, None]
    img[covered & cap_px] = CAP_COLOR.astype(np.float32) * shade[covered & cap_px][:, None]

    # edges: silhouette, crease (normal jump), depth jump
    edge = np.zeros((h, w), bool)
    # relative to the whole model's depth, never to the visible range (which is ~0 for a
    # face seen head-on and would turn float noise into edges)
    span = max(depth_extent, 1e-6)
    depth_img = np.where(covered, depth_img, 0.0)
    for dy, dx in ((0, 1), (1, 0)):
        sa = (slice(0, h - dy), slice(0, w - dx))
        sb = (slice(dy, h), slice(dx, w))
        ca, cb = covered[sa], covered[sb]
        differ = ca != cb
        both = ca & cb
        dots = np.einsum("ijk,ijk->ij", n[sa], n[sb])
        dz = np.abs(depth_img[sa] - depth_img[sb])
        e = differ | (both & ((dots < EDGE_ANGLE_COS) | (dz > 0.04 * span)))
        edge[sa] |= e
        edge[sb] |= e
    img[edge & covered] = EDGE_COLOR
    return img


def _label_font(px: int):
    try:
        return ImageFont.load_default(size=px)
    except TypeError:  # very old Pillow
        return ImageFont.load_default()


def _clip_mesh(mesh, plane: tuple[tuple, tuple]):
    """Cut away the half-space the plane normal points into; cap the cut."""
    point, normal = (np.array(v, float) for v in plane)
    normal /= np.linalg.norm(normal)
    cut = mesh.slice_plane(point, -normal, cap=True)
    if cut is None or len(cut.faces) == 0:
        raise ValueError("section plane removes the whole model")
    tri = cut.triangles
    dist = (tri - point) @ normal
    cap = (np.abs(dist) < 1e-5).all(axis=1)
    return cut, cap


AXIS_COLORS = {"X": (214, 52, 52), "Y": (40, 150, 70), "Z": (45, 90, 215)}
GROUND_COLOR = (120, 170, 120)
MARGIN = 0.10
ANNOTATED_MARGIN = 0.15  # room in the corners for the axis triad and the size labels
PROBE_TOL_PX = 2.5  # a probe point this many pixels off the depth buffer still counts as on it


def _normalise_views(views: list) -> list[dict]:
    out = []
    for v in views:
        if isinstance(v, str):
            out.append({"label": v, "basis": v, "section": None, "focus": None})
        else:
            out.append(
                {
                    "label": str(v["label"]),
                    "basis": v,
                    "section": v.get("section"),
                    "focus": v.get("focus"),
                }
            )
    return out


def _probe_visibility(
    probes: list[dict],
    verts_centre: np.ndarray,
    R: np.ndarray,
    mid: np.ndarray,
    scale: float,
    size: int,
    zbuf: np.ndarray,
) -> dict[str, list[int]]:
    """Per probe ``[seen, total]``: a point is seen when the depth buffer shows no surface
    in front of it ("mouth": an opening in the air) or shows a surface at its depth ("surface")."""
    tol = PROBE_TOL_PX / scale + 1e-3
    out: dict[str, list[int]] = {}
    for probe in probes:
        pts = np.asarray(probe["points"], float).reshape(-1, 3)
        cam = (pts - verts_centre) @ R.T
        px = np.floor((cam[:, 0] - mid[0]) * scale + size / 2).astype(int)
        py = np.floor(size / 2 - (cam[:, 1] - mid[1]) * scale).astype(int)
        depth = -cam[:, 2]
        inside = (px >= 0) & (px < size) & (py >= 0) & (py < size)
        seen = 0
        for k in np.flatnonzero(inside):
            z = zbuf[py[k], px[k]]
            if probe["kind"] == "mouth":
                seen += int(z >= depth[k] - tol)  # inf (nothing drawn) counts as free
            else:
                seen += int(np.isfinite(z) and abs(z - depth[k]) <= tol)
        out[probe["id"]] = [seen, len(pts)]
    return out


def _corner_arrow(draw, origin, vec, color, label, font, length):
    x0, y0 = origin
    dx, dy = vec[0] * length, -vec[1] * length  # screen y grows downwards
    if math.hypot(vec[0], vec[1]) < 0.22:  # pointing at or away from the viewer: a ring
        draw.ellipse([x0 - 5, y0 - 5, x0 + 5, y0 + 5], outline=color, width=2)
        draw.text((x0 + 7, y0 - 14), label, fill=color, font=font)
        return
    x1, y1 = x0 + dx, y0 + dy
    draw.line([x0, y0, x1, y1], fill=color, width=3)
    back = math.atan2(dy, dx) + math.pi
    for da in (0.5, -0.5):
        draw.line(
            [x1, y1, x1 + 9 * math.cos(back + da), y1 + 9 * math.sin(back + da)],
            fill=color,
            width=3,
        )
    norm = math.hypot(dx, dy)
    lx, ly = x1 + 7 * dx / norm - 5, y1 + 7 * dy / norm - 9
    draw.text((lx, ly), label, fill=color, font=font)


def _annotate(tile, R, cell, bounds, font, small):
    """Axis triad (bottom left), size labels (bottom right) on a finished tile."""
    draw = ImageDraw.Draw(tile)
    length = cell * 0.065
    origin = (cell * 0.085, cell * 0.895)
    for k, name in enumerate("XYZ"):
        vec = R[:2, k]  # screen right / up component of the world axis
        _corner_arrow(draw, origin, vec, AXIS_COLORS[name], name, font, length)
    lo, hi = bounds
    d = hi - lo
    rows = [f"X {d[0]:.1f} / Y {d[1]:.1f} / Z {d[2]:.1f} mm", "green line: Z=0 floor"]
    line = small.size if hasattr(small, "size") else 12
    x = cell * 0.40
    for i, text in enumerate(rows):
        draw.text(
            (x, cell * 0.985 - (len(rows) - i) * (line + 3)), text, fill=(60, 66, 80), font=small
        )


def _ground_lines(size, R, centre, mid, scale, bounds) -> np.ndarray:
    """Pixel mask of the Z=0 footprint of the bounding box (an outline on the floor plane)."""
    lo, hi = bounds
    corners = np.array(
        [(lo[0], lo[1], 0), (hi[0], lo[1], 0), (hi[0], hi[1], 0), (lo[0], hi[1], 0)], float
    )
    cam = (corners - centre) @ R.T
    sx = (cam[:, 0] - mid[0]) * scale + size / 2
    sy = size / 2 - (cam[:, 1] - mid[1]) * scale
    mask = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(mask)
    pts = list(zip(sx.tolist(), sy.tolist(), strict=True))
    width = max(1, size // 330)
    for i in range(4):
        a, b = pts[i], pts[(i + 1) % 4]
        d.line([a, b], fill=255, width=width)
    return np.asarray(mask) > 0


def run(job: dict) -> dict:
    import trimesh

    path = job["model_path"]
    ext = os.path.splitext(path)[1].lower()
    if ext in (".stl", ".3mf", ".glb", ".obj", ".ply"):
        mesh = trimesh.load(path, force="mesh", process=True)
    else:
        from _w_analyze import ocp_path, stl_from_shape
        from build123d import import_step

        mesh = stl_from_shape(
            import_step(ocp_path(path)),
            os.path.join(os.getcwd(), "render.stl"),
            job.get("tolerance", 0.02),
            job.get("angular_tolerance", 0.15),
        )
    views = _normalise_views(job["views"])
    max_side = int(job["max_side_px"])
    if len(mesh.faces) == 0:
        raise ValueError("model has no triangles")
    probes: list[dict] = job.get("probes") or []
    png_path = job.get("png_path")
    annotate = bool(job.get("show_dimensions"))
    margin = ANNOTATED_MARGIN if annotate else MARGIN
    full_bounds = mesh.bounds.copy()

    global_cap = np.zeros(len(mesh.faces), bool)
    global_mesh = mesh
    if job.get("section_plane"):
        global_mesh, global_cap = _clip_mesh(mesh, job["section_plane"])

    n = len(views)
    cols = math.ceil(math.sqrt(n))
    rows = math.ceil(n / cols)
    cell = max_side // max(cols, rows)
    report_cell = int(job.get("report_cell") or cell)
    W, H = cols * cell, rows * cell
    sheet = Image.new("RGB", (W, H), BACKGROUND)
    draw = ImageDraw.Draw(sheet)
    font = _label_font(max(11, cell // 22))
    small = _label_font(max(10, cell // 30))

    visible: dict[str, dict[str, list[int]]] = {}
    ppm: dict[str, float] = {}
    failed: dict[str, str] = {}
    cut_cache: dict[str, tuple] = {}
    for i, view in enumerate(views):
        label = view["label"]
        vmesh, cap = global_mesh, global_cap
        if view["section"] is not None:
            key = repr(view["section"])
            try:
                if key not in cut_cache:
                    cut_cache[key] = _clip_mesh(mesh, view["section"])
                vmesh, cap = cut_cache[key]
            except ValueError as exc:
                failed[label] = str(exc)
                continue
        verts = vmesh.vertices.astype(float)
        tris = vmesh.faces.astype(np.int64)
        normals_w = vmesh.face_normals.astype(float)
        centre = verts.mean(axis=0)
        R = _basis(view["basis"])
        cam = (verts - centre) @ R.T
        nrm = normals_w @ R.T
        ss = SS_MAX if (cell <= SS_PIXEL_BUDGET and png_path) else 1
        size = cell * ss
        lo, hi = cam[:, :2].min(axis=0), cam[:, :2].max(axis=0)
        if view["focus"] is not None:  # a close-up: frame the region, not the whole model
            f_centre = (np.array(view["focus"][0], float) - centre) @ R.T
            half = max(float(view["focus"][1]), 1e-3)
            lo, hi = f_centre[:2] - half, f_centre[:2] + half
        extent = max(float((hi - lo).max()), 1e-6)
        scale = size * (1 - 2 * margin) / extent
        mid = (lo + hi) / 2
        ppm[label] = report_cell * (1 - 2 * margin) / extent
        sx = (cam[:, 0] - mid[0]) * scale + size / 2
        sy = size / 2 - (cam[:, 1] - mid[1]) * scale
        xy = np.stack([sx, sy], axis=1)
        depth = -cam[:, 2]  # smaller = nearer to the camera
        tid, depth_img = _raster(xy, depth, tris, size, size)
        if probes:
            visible[label] = _probe_visibility(probes, centre, R, mid, scale, size, depth_img)
        if not png_path:
            continue
        img = _shade(tid, nrm, cap, depth_img, float(np.ptp(depth)))
        if annotate:
            lines = _ground_lines(size, R, centre, mid, scale, full_bounds)
            img[lines & (tid < 0)] = GROUND_COLOR
        tile = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).resize(
            (cell, cell), Image.Resampling.BOX
        )
        if annotate:
            _annotate(tile, R, cell, full_bounds, font, small)
        cx, cy = (i % cols) * cell, (i // cols) * cell
        sheet.paste(tile, (cx, cy))
        draw.rectangle([cx, cy, cx + cell - 1, cy + cell - 1], outline=(200, 204, 212))
        draw.text((cx + 8, cy + 6), label, fill=(60, 66, 80), font=font)
    if png_path:
        sheet.save(png_path, format="PNG", optimize=True)
    result: dict = {"ok": True, "size": [W, H]}
    if probes:
        result["visible"] = visible
        result["ppm"] = ppm
    if failed:
        result["failed"] = failed
    return result
