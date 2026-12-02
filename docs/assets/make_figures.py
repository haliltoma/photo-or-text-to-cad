"""Generates the animated README figures (hero.svg). Run: python3 docs/assets/make_figures.py

Pure SVG + CSS animation: no script, no external resource, so GitHub renders it inside <img>.
"""
import math
from pathlib import Path

C, S = math.cos(math.radians(30)), math.sin(math.radians(30))
K, OX, OY = 3.5, 290, 158  # scale and origin of the isometric projection
W, D, H, T = 60, 40, 34, 4  # the L bracket the line delivered in its first real run (mm)


def P(x, y, z):
    return (OX + (x - y) * C * K, OY + (x + y) * S * K - z * K)


def poly(pts, cls):
    return '<polygon class="%s" points="%s"/>' % (cls, " ".join("%.1f,%.1f" % P(*p) for p in pts))


def line(a, b, cls):
    (x1, y1), (x2, y2) = P(*a), P(*b)
    return '<line class="%s" x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>' % (cls, x1, y1, x2, y2)


def hole_xy(x, y, z, r):
    ox, oy = P(x, y, z)
    return '<ellipse class="hole" cx="%.1f" cy="%.1f" rx="%.1f" ry="%.1f"/>' % (
        ox, oy, r * math.sqrt(2) * C * K, r * math.sqrt(2) * S * K)


def hole_xz(x, y, z, r):
    ox, oy = P(x, y, z)
    return '<circle class="hole" r="%.1f" transform="matrix(%.4f %.4f 0 -1 %.1f %.1f)"/>' % (r * K, C, S, ox, oy)


def dim(a, b, txt, dx, dy, cls):
    (x1, y1), (x2, y2) = P(*a), P(*b)
    return (
        '<g class="dim %s"><line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/><circle cx="%.1f" cy="%.1f" r="2.5"/>'
        '<circle cx="%.1f" cy="%.1f" r="2.5"/><text x="%.1f" y="%.1f">%s</text></g>'
        % (cls, x1 + dx, y1 + dy, x2 + dx, y2 + dy, x1 + dx, y1 + dy, x2 + dx, y2 + dy,
           (x1 + x2) / 2 + dx * 2.1, (y1 + y2) / 2 + dy * 2.1 + 4, txt))


solid = [
    poly([(0, T, T), (W, T, T), (W, T, H), (0, T, H)], "f-left"),
    poly([(0, 0, H), (W, 0, H), (W, T, H), (0, T, H)], "f-top"),
    poly([(W, 0, 0), (W, T, 0), (W, T, H), (W, 0, H)], "f-right"),
    poly([(0, T, T), (W, T, T), (W, D, T), (0, D, T)], "f-top"),
    poly([(W, T, 0), (W, D, 0), (W, D, T), (W, T, T)], "f-right"),
    poly([(0, D, 0), (W, D, 0), (W, D, T), (0, D, T)], "f-left"),
]
holes = [hole_xy(15, 28, T, 2.25), hole_xy(45, 28, T, 2.25), hole_xz(15, T, 22, 2.25), hole_xz(45, T, 22, 2.25)]
edges = [((0, D, 0), (W, D, 0)), ((W, D, 0), (W, 0, 0)), ((W, 0, 0), (W, 0, H)), ((W, 0, H), (0, 0, H)),
         ((0, 0, H), (0, T, H)), ((0, T, H), (0, T, T)), ((0, T, T), (0, D, T)), ((0, D, T), (0, D, 0)),
         ((0, D, T), (W, D, T)), ((W, D, T), (W, D, 0)), ((W, D, T), (W, T, T)), ((W, T, T), (0, T, T)),
         ((W, T, T), (W, T, H)), ((W, T, H), (0, T, H)), ((W, T, H), (W, 0, H))]
wire = "".join(line(a, b, "edge") for a, b in edges)
grid = "".join(line((i, -10, 0), (i, 50, 0), "grid") for i in range(-10, 71, 10))
grid += "".join(line((-10, j, 0), (70, j, 0), "grid") for j in range(-10, 51, 10))

top = P(0, 0, H)[1] - 6
bot = P(W, D, 0)[1] + 6
h = bot - top
left, right = P(0, D, 0)[0] - 12, P(W, 0, 0)[0] + 12
dims = (dim((0, D, 0), (W, D, 0), "60 mm", -12, 14, "d1") + dim((W, D, 0), (W, 0, 0), "40 mm", 14, 12, "d2")
        + dim((W, 0, 0), (W, 0, H), "34 mm", 20, 0, "d3"))
checks = ["✓ hacim 16 545,53 mm³", "✓ delik konumları ±0,20 mm", "✓ su geçirmez mesh", "✓ G-code profille uyumlu"]
chk = "".join(
    '<g class="chk c%d"><rect x="575" y="%d" width="262" height="30" rx="15"/><text x="593" y="%d">%s</text></g>'
    % (i + 1, 96 + i * 44, 116 + i * 44, t) for i, t in enumerate(checks))

svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 400" width="880" role="img" aria-label="Katman katman basılan ve ölçüleri doğrulanan bir L braketin izometrik çizimi">
<title>cadai-maker: tariften doğrulanmış modele</title>
<style>
:root{{--ink:#57606a;--muted:#8b949e;--accent:#1098ad;--ok:#2f9e44;--top:#a5d8e6;--left:#74b3c4;--right:#4c8a9c;--hole:#ffffff;--grid:#d8dee4;--chip:#e6f4ea}}
@media (prefers-color-scheme: dark){{:root{{--ink:#c9d1d9;--muted:#8b949e;--accent:#3bc9db;--ok:#51cf66;--top:#3e8ea0;--left:#2c6f80;--right:#1f5261;--hole:#0d1117;--grid:#30363d;--chip:#12261a}}}}
text{{font-family:ui-sans-serif,-apple-system,"Segoe UI",Helvetica,Arial,sans-serif;font-size:14px;fill:var(--ink)}}
.grid{{stroke:var(--grid);stroke-width:1}}
.edge{{stroke:var(--accent);stroke-width:1.3;stroke-linecap:round;stroke-dasharray:4 5;opacity:.8}}
.f-top{{fill:var(--top)}}.f-left{{fill:var(--left)}}.f-right{{fill:var(--right)}}
.f-top,.f-left,.f-right{{stroke:var(--ink);stroke-width:.8;stroke-linejoin:round}}
.hole{{fill:var(--hole);stroke:var(--ink);stroke-width:.8}}
#rise{{animation:rise 14s linear infinite}}
@keyframes rise{{0%,6%{{transform:translateY({h:.1f}px)}}52%,100%{{transform:translateY(0)}}}}
.nozzle{{animation:noz 14s linear infinite}}
@keyframes noz{{0%{{transform:translateY({h:.1f}px);opacity:0}}6%{{transform:translateY({h:.1f}px);opacity:1}}52%{{transform:translateY(0);opacity:1}}58%,100%{{transform:translateY(-22px);opacity:0}}}}
.nozzle .head{{animation:sweep 1.5s ease-in-out infinite alternate}}
@keyframes sweep{{from{{transform:translateX(-95px)}}to{{transform:translateX(150px)}}}}
.nozzle polygon{{fill:var(--accent)}}.nozzle line{{stroke:var(--accent);stroke-width:1.4;stroke-dasharray:3 4;opacity:.55}}
.dim line{{stroke:var(--muted);stroke-width:1}}.dim circle{{fill:var(--muted)}}
.dim text{{font-size:13px;text-anchor:middle;font-variant-numeric:tabular-nums}}
.dim,.chk{{opacity:0;animation:show 14s ease-out infinite}}
.d1{{animation-delay:0s}}.d2{{animation-delay:.45s}}.d3{{animation-delay:.9s}}
.c1{{animation-delay:1.5s}}.c2{{animation-delay:2.2s}}.c3{{animation-delay:2.9s}}.c4{{animation-delay:3.6s}}
@keyframes show{{0%,54%{{opacity:0;transform:translateY(6px)}}60%,93%{{opacity:1;transform:translateY(0)}}100%{{opacity:0}}}}
.chk rect{{fill:var(--chip);stroke:var(--ok);stroke-width:1}}.chk text{{fill:var(--ok);font-weight:600;font-size:13.5px}}
.cap{{font-size:12.5px;fill:var(--muted)}}
@media (prefers-reduced-motion: reduce){{#rise,.nozzle,.nozzle .head,.dim,.chk{{animation:none;opacity:1}}.nozzle{{opacity:0}}}}
</style>
<defs><clipPath id="built"><rect id="rise" x="{left - 60:.1f}" y="{top:.1f}" width="{right - left + 120:.1f}" height="{h + 30:.1f}"/></clipPath></defs>
<g>{grid}</g>
<g>{wire}</g>
<g clip-path="url(#built)">{"".join(solid)}{"".join(holes)}</g>
<g class="nozzle"><line x1="{left - 40:.1f}" y1="{top:.1f}" x2="{right + 40:.1f}" y2="{top:.1f}"/><g class="head"><polygon points="{OX - 9:.1f},{top - 16:.1f} {OX + 9:.1f},{top - 16:.1f} {OX:.1f},{top - 2:.1f}"/></g></g>
{dims}
{chk}
<text class="cap" x="24" y="388">Tarif → tasarım özeti → parametrik model → sayısal ve görsel doğrulama → basılabilirlik → dilimleme → teslim</text>
</svg>'''
Path(__file__).with_name("hero.svg").write_text(svg, encoding="utf-8")
print("hero.svg", len(svg))
