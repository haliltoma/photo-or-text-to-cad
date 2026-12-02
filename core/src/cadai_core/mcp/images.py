"""Pictures for the model: PNG, longest side at most 1092 px (one full image in the standard
vision tier, docs/research/06 section 2). Pillow is imported on first use only."""

from __future__ import annotations

import io

from cadai_core.mcp.errors import ToolError

MAX_SIDE_PX = 1092
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def fit_png(data: bytes, max_side: int = MAX_SIDE_PX) -> tuple[bytes, int, int]:
    """``(png bytes, width, height)``; the picture is shrunk (never enlarged) if it is bigger."""
    if not data.startswith(PNG_MAGIC):
        raise ToolError("The render artifact is not a PNG file; cannot show it.")
    from PIL import Image

    try:
        with Image.open(io.BytesIO(data)) as img:
            width, height = img.size
            if max(width, height) <= max_side:
                return data, width, height
            scale = max_side / max(width, height)
            size = (max(1, round(width * scale)), max(1, round(height * scale)))
            small = img.convert("RGBA" if "A" in img.getbands() else "RGB").resize(
                size, Image.Resampling.LANCZOS
            )
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ToolError(f"The render artifact could not be read as an image ({exc}).") from None
    out = io.BytesIO()
    small.save(out, format="PNG", optimize=True)
    return out.getvalue(), size[0], size[1]
