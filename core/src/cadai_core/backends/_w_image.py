"""Sandboxed worker: turn an untrusted picture into a small, clean PNG or JPEG for the model.

Runs inside the same kernel sandbox as the model-script and mesh workers. The parent never opens
the file. Rules: the format must be one of the allow-list (by CONTENT, not by name); the pixel
count is checked from the header before anything is decoded; only the first frame is used; the
EXIF orientation is applied and ALL metadata (EXIF, GPS, ICC, text chunks) is dropped because the
output is re-encoded without any of it; the long side is at most ``max_side``; the picture is
never enlarged.
"""

from __future__ import annotations

import os

ALLOWED_FORMATS = {"PNG", "JPEG", "MPO", "WEBP", "GIF", "BMP", "TIFF"}


def run(job: dict) -> dict:
    from PIL import Image, ImageOps

    max_pixels = int(job["max_pixels"])
    max_side = int(job["max_side"])
    Image.MAX_IMAGE_PIXELS = max_pixels  # Pillow's own bomb guard too (it warns at 1x, fails at 2x)
    try:
        img = Image.open(job["input_path"])  # reads the header only
    except Image.UnidentifiedImageError:
        return {"ok": False, "error": "not an image Pillow can read (is it HEIC, or another file?)"}
    except Image.DecompressionBombError:
        return {"ok": False, "error": f"image has more than {max_pixels} pixels"}
    fmt = img.format or "?"
    if fmt not in ALLOWED_FORMATS:
        return {"ok": False, "error": f"image format {fmt} is not accepted"}
    width, height = img.size
    if width < 1 or height < 1 or width * height > max_pixels:
        return {
            "ok": False,
            "error": f"image is {width}x{height} = {width * height / 1e6:.0f} MP; "
            f"the limit is {max_pixels / 1e6:.0f} MP",
        }
    frames = int(getattr(img, "n_frames", 1) or 1)
    try:
        img.seek(0)  # the first frame of an animation or a multi-page file
        img.load()
        img = ImageOps.exif_transpose(img)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        return {"ok": False, "error": f"image is damaged: {type(exc).__name__}: {exc}"[:300]}
    oriented = img.size
    has_alpha = "A" in img.getbands() or "transparency" in img.info
    if img.mode not in ("RGB", "RGBA", "L", "LA"):
        img = img.convert("RGBA" if has_alpha else "RGB")
    img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)  # never enlarges
    # lossless formats and transparency stay PNG; photographs become JPEG (much smaller)
    as_png = has_alpha or fmt in ("PNG", "GIF", "BMP") or img.mode in ("L", "LA") and fmt == "PNG"
    out = job["out_path"]
    if as_png:
        img.save(out, format="PNG", optimize=True)
        mime = "image/png"
    else:
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        img.save(out, format="JPEG", quality=85, optimize=True)
        mime = "image/jpeg"
    return {
        "ok": True,
        "size": [img.size[0], img.size[1]],
        "orig": [oriented[0], oriented[1]],
        "format": fmt,
        "frames": frames,
        "mime": mime,
        "bytes": os.path.getsize(out),
    }
