"""Headless contact sheet: input image + 4 views of a mesh (numpy z-buffer point splatting).

No GUI/OpenGL needed. Vertices are shaded by normal and splatted with a 3x3 kernel
into a depth buffer at 2x resolution, then downsampled.
"""
from __future__ import annotations

import numpy as np
import trimesh
from PIL import Image, ImageDraw, ImageFont

MAX_LONG_SIDE = 1568


def _rot(az_deg: float, el_deg: float) -> np.ndarray:
    az, el = np.radians(az_deg), np.radians(el_deg)
    ry = np.array([[np.cos(az), 0, np.sin(az)], [0, 1, 0], [-np.sin(az), 0, np.cos(az)]])
    rx = np.array([[1, 0, 0], [0, np.cos(el), -np.sin(el)], [0, np.sin(el), np.cos(el)]])
    return rx @ ry


def render_view(mesh: trimesh.Trimesh, az: float, el: float, size: int, up_axis: int = 1) -> Image.Image:
    ss = 2
    S = size * ss
    # Splat vertices plus face centroids (denser coverage at grazing angles).
    tri = np.asarray(mesh.vertices, dtype=np.float64)[np.asarray(mesh.faces)]
    v = np.concatenate([np.asarray(mesh.vertices, dtype=np.float64), tri.mean(axis=1)])
    n = np.concatenate([np.asarray(mesh.vertex_normals, dtype=np.float64), np.asarray(mesh.face_normals, dtype=np.float64)])
    # Make "up" the +Y axis of the render space.
    if up_axis == 2:
        P = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], dtype=np.float64)
        v, n = v @ P.T, n @ P.T
    c = (v.min(0) + v.max(0)) / 2
    r = float(np.linalg.norm(v.max(0) - v.min(0))) / 2 or 1.0
    R = _rot(az, el)
    pv = (v - c) @ R.T
    pn = n @ R.T
    px = ((pv[:, 0] / r * 0.46 + 0.5) * S).astype(int)
    py = ((0.5 - pv[:, 1] / r * 0.46) * S).astype(int)
    depth = pv[:, 2]  # camera looks down -z; larger z = closer
    light = np.array([0.35, 0.55, 0.75]); light /= np.linalg.norm(light)
    lam = np.clip(pn @ light, 0, 1) * 0.75 + 0.25 * np.clip(pn[:, 2], 0, 1) + 0.12
    shade = np.clip(lam, 0, 1)

    zbuf = np.full((S, S), -np.inf)
    col = np.zeros((S, S))
    order = np.argsort(depth)  # far -> near; later writes win
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            x, y = px[order] + dx, py[order] + dy
            ok = (x >= 0) & (x < S) & (y >= 0) & (y < S)
            x, y, d, s = x[ok], y[ok], depth[order][ok], shade[order][ok]
            cur = zbuf[y, x]
            win = d > cur
            zbuf[y[win], x[win]] = d[win]
            col[y[win], x[win]] = s[win]
    mask = np.isfinite(zbuf)
    img = np.where(mask, 40 + col * 200, 235).astype(np.uint8)
    rgb = np.stack([img, img, np.where(mask, np.clip(img * 1.02, 0, 255), 235)], axis=-1).astype(np.uint8)
    return Image.fromarray(rgb).resize((size, size), Image.LANCZOS)


def _font(sz: int):
    try:
        import matplotlib
        import os
        return ImageFont.truetype(os.path.join(matplotlib.get_data_path(), "fonts/ttf/DejaVuSans.ttf"), sz)
    except Exception:  # noqa: BLE001
        return ImageFont.load_default()


def make_sheet(image_path: str, mesh: trimesh.Trimesh, out_png: str, title: str = "", up_axis: int = 1) -> None:
    cell = 512
    W, H = cell * 3, cell * 2
    sheet = Image.new("RGB", (W, H), (235, 235, 235))
    inp = Image.open(image_path).convert("RGBA")
    bg = Image.new("RGBA", inp.size, (235, 235, 235, 255))
    bg.alpha_composite(inp)
    inp = bg.convert("RGB")
    inp.thumbnail((cell, H - 40))
    sheet.paste(inp, ((cell - inp.width) // 2, (H - inp.height) // 2))
    views = [("front", 0, 0), ("side", 90, 0), ("back", 180, 0), ("3/4 top", 35, 28)]
    d = ImageDraw.Draw(sheet)
    f = _font(20)
    d.text((10, 8), f"input {title}", fill=(20, 20, 20), font=f)
    for i, (name, az, el) in enumerate(views):
        x, y = cell + (i % 2) * cell, (i // 2) * cell
        sheet.paste(render_view(mesh, az, el, cell, up_axis), (x, y))
        d.text((x + 10, y + 8), name, fill=(20, 20, 20), font=f)
    scale = MAX_LONG_SIDE / max(sheet.size)
    if scale < 1:
        sheet = sheet.resize((int(sheet.width * scale), int(sheet.height * scale)), Image.LANCZOS)
    sheet.save(out_png)


if __name__ == "__main__":
    import sys
    # usage: python render_sheet.py <input image> <mesh.stl> <out.png> [title]
    make_sheet(sys.argv[1], trimesh.load(sys.argv[2], process=False), sys.argv[3], title=sys.argv[4] if len(sys.argv) > 4 else "")
