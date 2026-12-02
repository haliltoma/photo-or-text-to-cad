"""Rasterise packaging/icon/icon.svg's geometry to packaging/icon/icon.png (1024 px) with Pillow.

Run: python make_icon.py <out.png>   (Pillow only; the SVG is the human-readable source of the same shapes.)
electron-builder turns the PNG into .icns and .ico itself.
"""
import sys
from PIL import Image, ImageDraw

S = 4  # supersampling
W = 1024 * S


def sc(v):
    return int(v * S)


img = Image.new("RGBA", (W, W), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle([sc(100), sc(100), sc(924), sc(924)], radius=sc(184), fill="#1d2823",
                    outline="#2f3d37", width=sc(8))
d.polygon([(sc(x), sc(y)) for x, y in [(330, 250), (470, 250), (470, 590), (700, 590), (700, 730), (330, 730)]],
          fill="#4fc3d6")
for cx, cy in [(400, 330), (400, 480), (590, 660)]:
    d.ellipse([sc(cx - 30), sc(cy - 30), sc(cx + 30), sc(cy + 30)], fill="#1d2823")
ink = "#dce1de"
w = sc(14)
for p in [((330, 800), (700, 800)), ((330, 780), (330, 820)), ((700, 780), (700, 820))]:
    d.line([(sc(p[0][0]), sc(p[0][1])), (sc(p[1][0]), sc(p[1][1]))], fill=ink, width=w)
    for x, y in p:
        d.ellipse([sc(x) - w // 2, sc(y) - w // 2, sc(x) + w // 2, sc(y) + w // 2], fill=ink)
img.resize((1024, 1024), Image.LANCZOS).save(sys.argv[1])
