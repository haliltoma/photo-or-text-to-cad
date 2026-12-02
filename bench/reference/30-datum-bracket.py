import math, sys
from _expert import *

PART_ID, LEVEL = "30-datum-bracket", "expert"
P = dict(pitch=13.6, pcd_r=9.0, wall_hole_z=22.0)
VARIANTS = {"hole_pitch_13p8": {"pitch": 13.8}, "pcd_radius_9p4": {"pcd_r": 9.4}, "wall_hole_z_21p5": {"wall_hole_z": 21.5},
            "pcd_rotated_30": {"pcd_rot": 30.0}, "tab_hole_49": {"tab_hole_x": 49.0}}
SUBTLE = ["hole_pitch_13p8", "pcd_radius_9p4", "wall_hole_z_21p5"]
BOSS = (0.0, 20.0)


def base_xs(pitch):
    return [-45 + 11 + i * pitch for i in range(6)] if abs(pitch - 13.6) < 1e-9 else [-(5 * pitch / 2) + i * pitch for i in range(6)]


def pcd_pts(r, rot=0.0):
    return [(BOSS[0] + r * math.cos(math.radians(a + rot)), BOSS[1] + r * math.sin(math.radians(a + rot))) for a in (90, 210, 330)]


def build(shift=0.0, drop=False, **over):
    q = {**P, "pcd_rot": 0.0, "tab_hole_x": 50.0, **over}
    p = box(-45, 45, 0, 40, 0, 6) + box(-45, 45, 0, 6, 0, 34)
    for x0 in (28, -32):
        p += prism([(x0, 6, 6), (x0, 26, 6), (x0, 6, 26)], (4, 0, 0))
    p += cyl(12, 8, BOSS[0], BOSS[1], 6)
    if not drop:
        p += box(45, 55, 12, 24, 0, 6)
        p -= cyl(2.5, 8, q["tab_hole_x"], 18, -1)
    for i, x in enumerate(base_xs(q["pitch"])):
        p -= cyl(2.5, 8, x + (shift if i == 0 else 0), 34, -1)
    for x in (-22, 0, 22):
        p -= cyl_y(3.0, -1, 7, x, q["wall_hole_z"])
    p -= cyl(5.0, 16, BOSS[0], BOSS[1], -1)
    for x, y in pcd_pts(q["pcd_r"], q["pcd_rot"]):
        p -= cyl(1.7, 16, x, y, -1)
    return p


def pts():
    s, v = [], []
    for i, x in enumerate(base_xs(13.6)):
        a, b = hole_pts((x, 34, 3), "z", 2.5, label=f"base hole {i}"); s += a; v += b
    for i, x in enumerate((-22, 0, 22)):
        a, b = hole_pts((x, 3, 22), "y", 3.0, label=f"wall hole {i}"); s += a; v += b
    a, b = hole_pts((0, 20, 10), "z", 5.0, label="centre hole"); s += a; v += b
    for i, (x, y) in enumerate(pcd_pts(9.0)):
        a, b = hole_pts((x, y, 10), "z", 1.7, label=f"pcd hole {i}"); s += a; v += b
    a, b = hole_pts((50, 18, 3), "z", 2.5, label="tab hole"); s += a; v += b
    s += [((0, 3, 10), "wall low"), ((30, 10, 8), "gusset +x"), ((-30, 10, 8), "gusset -x"), ((-40, 20, 3), "base -x"), ((40, 30, 3), "base +x"),
          ((50, 14, 3), "tab"), ((9.83, 25.68, 10), "boss ring"), ((-9.83, 25.68, 10), "boss ring 2"), ((0, 10.5, 10), "boss ring front")]
    v += [((0, 20, 16), "above boss"), ((-20, 20, 10), "above base left"), ((0, -5, 10), "behind wall"), ((50, 18, 8), "above tab"),
          ((60, 18, 3), "beyond tab"), ((0, 45, 3), "beyond front"), ((20, 12, 10), "above base"), ((30, 20, 20), "above gusset")]
    return s, v


SOLID, VOID = pts()
_w = lambda cx, cy, h: [cx - h, cy - h, cx + h, cy + h]  # noqa: E731
SECTIONS = [
    {"label": "YZ x=0.37", "origin": (0.37, 0, 0), "normal": (1, 0, 0), "u": (0, 1, 0), "perimeter": True, "tol_area": 1.2, "tol_perimeter": 1.0},
    {"label": "boss z=10.13", "origin": (0, 0, 10.13), "normal": (0, 0, 1), "u": (1, 0, 0), "window": [-14, 7, 14, 34],
     "perimeter": True, "tol_area": 3.5, "tol_perimeter": 1.5},
    {"label": "plan z=3.13", "origin": (0, 0, 3.13), "normal": (0, 0, 1), "perimeter": True, "tol_area": 3.0, "tol_perimeter": 3.0},
    {"label": "base hole 0 z=3.13", "origin": (0, 0, 3.13), "normal": (0, 0, 1), "u": (1, 0, 0), "window": _w(-34, 34, 4),
     "perimeter": True, "tol_area": 0.4, "tol_perimeter": 0.25},
    {"label": "base hole 5 z=3.13", "origin": (0, 0, 3.13), "normal": (0, 0, 1), "u": (1, 0, 0), "window": _w(34, 34, 4),
     "perimeter": True, "tol_area": 0.4, "tol_perimeter": 0.25},
    {"label": "wall XZ y=3.37", "origin": (0, 3.37, 0), "normal": (0, -1, 0), "u": (1, 0, 0), "perimeter": True, "tol_area": 1.0, "tol_perimeter": 1.2},
]
RAYS = []
for x in (-34, 34):
    RAYS += ring_rays((x, 34, 6), (0, 0, -1), 2.5, 0.06, f"base hole x={x}", first=True)
for x in (-22, 22):
    RAYS += ring_rays((x, 0, 22), (0, 1, 0), 3.0, 0.06, f"wall hole x={x}", first=True)
RAYS += ring_rays((0, 20, 14), (0, 0, -1), 5.0, 0.07, "centre hole", first=True)
for i in (0, 1):
    x, y = pcd_pts(9.0)[i]
    RAYS += ring_rays((x, y, 14), (0, 0, -1), 1.7, 0.06, f"pcd hole {i}", first=True)
RAYS += ring_rays((50, 18, 6), (0, 0, -1), 2.5, 0.06, "tab hole", first=True)
RAYS += [{"label": "boss top", "origin": (10, 20, 30), "dir": (0, 0, -1), "tol": 0.05, "first_hit": True},
         {"label": "gussets and boss along X y=10 z=8", "origin": (-60, 10, 8), "dir": (1, 0, 0), "tol": 0.08, "first_hit": True},
         {"label": "tab along X y=14 z=3", "origin": (70, 14, 3), "dir": (-1, 0, 0), "tol": 0.06, "first_hit": True}]
SURF = [((30, 16, 16), "gusset slope", 0.05), ((8, 20, 14), "boss top", 0.05), ((12, 20, 10), "boss side", 0.06),
        ((5, 20, 10), "centre hole wall", 0.06), ((10, 6, 20), "wall front", 0.05), ((-40, 20, 6), "base top", 0.05),
        ((52, 14, 6), "tab top", 0.05), ((10, 3, 34), "wall top", 0.05), ((55, 14, 3), "tab end", 0.05)]
COM_TOL = 0.12
GENUS = 14
COMPONENTS = 1
ANALYTIC = (90 * 40 * 6 + 90 * 6 * 28 + 2 * 0.5 * 20 * 20 * 4 + math.pi * 144 * 8 + 10 * 12 * 6
            - 6 * math.pi * 6.25 * 6 - 3 * math.pi * 9 * 6 - math.pi * 25 * 14 - 3 * math.pi * 1.7 ** 2 * 14 - math.pi * 6.25 * 6)

if __name__ == "__main__":
    main(sys.modules[__name__])
