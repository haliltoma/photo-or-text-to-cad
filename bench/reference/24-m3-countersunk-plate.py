import math, sys
from _expert import *

PART_ID, LEVEL = "24-m3-countersunk-plate", "expert"
P = dict(cs_angle=90.0, thru_d=3.4, nut_af=7.2, nut_rot=0.0, cs_top_d=6.7)
CS = [(-25, 10), (-25, -10)]
VARIANTS = {"countersink_82deg": {"cs_angle": 82.0}, "nut_pocket_af_7p0": {"nut_af": 7.0}, "nut_pocket_rotated_30": {"nut_rot": 30.0},
            "clearance_d_3p6": {"thru_d": 3.6}, "countersink_top_6p3": {"cs_top_d": 6.3}}
SUBTLE = ["countersink_82deg", "nut_pocket_af_7p0", "nut_pocket_rotated_30", "clearance_d_3p6"]


def build(shift=0.0, drop=False, **over):
    q = {**P, **over}
    p = box(-35, 35, -20, 20, 0, 6)
    half = math.radians(q["cs_angle"] / 2)
    r_thru, r_top = q["thru_d"] / 2, q["cs_top_d"] / 2
    depth = (r_top - r_thru) / math.tan(half)
    for i, (x, y) in enumerate(CS):
        x += shift if i == 0 else 0
        p -= cyl(r_thru, 8, x, y, -1)
        p -= Pos(x, y, 6 - depth) * Cone(r_thru, r_top + 0.1 * math.tan(half), depth + 0.1, align=CCM)
    # M4: Ø4.5 through hole + hex nut pocket from below
    p -= cyl(2.25, 8, 0, 0, -1)
    if not drop:
        R = q["nut_af"] / 2 / math.cos(math.radians(30))
        pts6 = [(R * math.cos(math.radians(60 * k + q["nut_rot"])), R * math.sin(math.radians(60 * k + q["nut_rot"])), -0.1) for k in range(6)]
        p -= prism(pts6, (0, 0, 3.6))
    # M5 obround slot along Y
    p -= cyl(2.75, 8, 25, -4, -1) + cyl(2.75, 8, 25, 4, -1) + box(22.25, 27.75, -4, 4, -1, 7)
    return p


def pts():
    s, v = merge(*[hole_pts((x, y, 2.2), "z", 1.7, label=f"M3 hole {i}") for i, (x, y) in enumerate(CS)])
    for i, (x, y) in enumerate(CS):
        v += [((x, y, 5.4), f"cone axis {i}"), ((x + 1.8, y, 5.2), f"cone inner +x {i}"), ((x, y + 1.8, 5.2), f"cone inner +y {i}")]
        s += [((x + 3.5, y, 5.2), f"around cone +x {i}"), ((x, y - 3.5, 5.2), f"around cone -y {i}")]
    v += [((0, 0, 1.5), "nut pocket centre"), ((2.9, 0, 1.5), "nut pocket +x"), ((0, 3.0, 1.5), "nut pocket +y"), ((0, -3.0, 1.5), "nut pocket -y"),
          ((0, 0, 5), "M4 hole"), ((25, 0, 3), "slot centre"), ((25, 6.0, 3), "slot end +"), ((25, -6.0, 3), "slot end -"), ((27.0, 0, 3), "slot side")]
    s += [((0, 4.2, 1.5), "beside nut flat"), ((4.8, 0, 1.5), "beyond nut corner"), ((-4.8, 0, 1.5), "beyond nut corner -"),
          ((2.85, 0, 5), "M4 hole wall"), ((3.0, 0, 4.2), "above nut pocket"), ((28.4, 0, 3), "slot wall +x"), ((25, 7.4, 3), "beyond slot end"),
          ((21.6, 3, 3), "slot wall -x"), ((10, 0, 3), "plate"), ((0, 15, 3), "plate +y"), ((30, -15, 3), "plate corner")]
    return s, v


SOLID, VOID = pts()
_w = lambda cx, cy, h: [cx - h, cy - h, cx + h, cy + h]
SECTIONS = []
for i, (x, y) in enumerate(CS):
    SECTIONS += [{"label": f"cone z=5.2 hole {i}", "origin": (0, 0, 5.2), "normal": (0, 0, 1), "u": (1, 0, 0), "window": _w(x, y, 4.5),
                  "perimeter": True, "tol_area": 0.4, "tol_perimeter": 0.2},
                 {"label": f"clearance z=2.13 hole {i}", "origin": (0, 0, 2.13), "normal": (0, 0, 1), "u": (1, 0, 0), "window": _w(x, y, 3.0),
                  "perimeter": True, "tol_area": 0.3, "tol_perimeter": 0.15}]
SECTIONS += [
    {"label": "hex pocket z=1.37", "origin": (0, 0, 1.37), "normal": (0, 0, 1), "u": (1, 0, 0), "window": _w(0, 0, 6),
     "perimeter": True, "tol_area": 0.4, "tol_perimeter": 0.3},
    {"label": "M4 hole z=4.77", "origin": (0, 0, 4.77), "normal": (0, 0, 1), "u": (1, 0, 0), "window": _w(0, 0, 4),
     "perimeter": True, "tol_area": 0.4, "tol_perimeter": 0.2},
    {"label": "slot z=3.13", "origin": (0, 0, 3.13), "normal": (0, 0, 1), "u": (1, 0, 0), "window": [20, -9, 30, 9],
     "perimeter": True, "tol_area": 0.5, "tol_perimeter": 0.4},
]
RAYS = [
    {"label": "along X through slot and nut pocket z=3", "origin": (45, 0, 3), "dir": (-1, 0, 0), "tol": 0.06, "first_hit": True},
    {"label": "along Y through nut pocket z=1.75", "origin": (0, -30, 1.75), "dir": (0, 1, 0), "tol": 0.06, "first_hit": True},
    {"label": "along Y through slot z=3", "origin": (25, -30, 3), "dir": (0, 1, 0), "tol": 0.06, "first_hit": True},
]
for i, (x, y) in enumerate(CS):
    RAYS += ring_rays((x, y, 0), (0, 0, 1), 1.7, 0.06, f"M3 hole {i}", first=True)
RAYS += ring_rays((0, 0, 6), (0, 0, -1), 2.25, 0.06, "M4 hole", first=True)
_a = math.radians(30)
SURF = []
for i, (x, y) in enumerate(CS):
    SURF += [((x + 2.525 * math.cos(_a), y + 2.525 * math.sin(_a), 5.175), f"cone mid {i}", 0.05),
             ((x + 3.35 * math.cos(_a), y + 3.35 * math.sin(_a), 6.0), f"cone rim {i}", 0.05),
             ((x + 1.7 * math.cos(_a), y + 1.7 * math.sin(_a), 4.35), f"cone foot {i}", 0.05)]
_R = 3.6 / math.cos(math.radians(30))
SURF += [((_R, 0, 1.75), "hex corner edge", 0.05), ((0, 3.6, 1.75), "hex flat", 0.05), ((3.0, 0.5, 3.5), "hex ceiling", 0.05),
         ((27.75, 0, 3), "slot wall", 0.05), ((25, 6.75, 3), "slot end", 0.05), ((10, 10, 6), "top", 0.05)]
COM_TOL = 0.1
GENUS = 4
COMPONENTS = 1


def _analytic():
    v = 70 * 40 * 6.0
    for _ in CS:
        v -= math.pi * 1.7 ** 2 * 4.35 + math.pi * 1.65 / 3 * (1.7 ** 2 + 1.7 * 3.35 + 3.35 ** 2)
    v -= 3 * math.sqrt(3) / 2 * _R ** 2 * 3.5 + math.pi * 2.25 ** 2 * 2.5
    v -= (5.5 * 8 + math.pi * 2.75 ** 2) * 6
    return v


ANALYTIC = _analytic()

if __name__ == "__main__":
    main(sys.modules[__name__])
