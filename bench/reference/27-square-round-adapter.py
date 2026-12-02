import math, sys
from _expert import *

PART_ID, LEVEL = "27-square-round-adapter", "expert"
P = dict(mid_z=15.0, mid_r=10.0, hole_d=4.5, wall=2.0)
HOLES = [(24, 24), (-24, 24), (24, -24), (-24, -24)]
# (z, side, corner radius) of the outer sections; the inner sections are side-4 / radius-2
OUTER = [(0.0, 40.0, 4.0), (15.0, 34.0, 10.0), (30.0, 28.0, 13.5)]
VARIANTS = {"mid_section_at_z16": {"mid_z": 16.0}, "flange_holes_4p9": {"hole_d": 4.9}, "mid_corner_r8": {"mid_r": 8.0},
            "wall_2p4": {"wall": 2.4}}
SUBTLE = ["mid_section_at_z16", "flange_holes_4p9", "mid_corner_r8"]


def S(z, s, r):
    return Pos(0, 0, z) * RectangleRounded(s, s, r)


def build(shift=0.0, drop=False, **over):
    q = {**P, **over}
    w = q["wall"]
    (z0, s0, r0), (z1, s1, r1), (z2, s2, r2) = OUTER
    z1 = q["mid_z"]
    r1 = q["mid_r"]
    outer = loft([S(z0, s0, r0), S(z1, s1, r1), S(z2, s2, r2)], ruled=True)
    # inner: same sections, side - 2w, radius - w; extended straight down through the flange and up past the top
    k = (z2 - z1)
    ext = 0.5
    s_top, r_top = (s2 - 2 * w) + (s2 - s1) / k * ext, (r2 - w) + (r2 - r1) / k * ext
    inner = loft([S(-4, s0 - 2 * w, r0 - w), S(z0, s0 - 2 * w, r0 - w), S(z1, s1 - 2 * w, r1 - w), S(z2, s2 - 2 * w, r2 - w),
                  S(z2 + ext, s_top, r_top)], ruled=True)
    flange = fillet(box(-28, 28, -28, 28, -3, 0).edges().filter_by(Axis.Z), 4)
    p = outer + flange
    p -= inner
    for i, (x, y) in enumerate(HOLES):
        if drop and i == 3:
            continue
        p -= cyl(q["hole_d"] / 2, 6, x, y - (shift if i == 0 else 0), -4)
    return p


def pts():
    s, v = merge(*[hole_pts((x, y, -1.5), "z", 2.25, label=f"flange hole {i}") for i, (x, y) in enumerate(HOLES)])
    s += [((17.5, 0, 7.5), "wall +x low"), ((-17.5, 0, 7.5), "wall -x low"), ((0, 17.5, 7.5), "wall +y low"), ((0, -17.5, 7.5), "wall -y low"),
          ((14.5, 0, 22.5), "wall +x high"), ((0, -14.5, 22.5), "wall -y high"), ((13.364, 13.364, 15), "wall corner mid"),
          ((22, 0, -1.5), "flange +x"), ((0, -22, -1.5), "flange -y"), ((-14.5, 0, 22.5), "wall -x high")]
    v += [((0, 0, 7.5), "bore low"), ((0, 0, -1.5), "bore flange"), ((0, 0, 31), "above"), ((16.5, 0, 25), "outside high"),
          ((13.5, 0, 15), "inside mid"), ((30, 0, -1.5), "beyond flange"), ((0, 0, -5), "below"), ((8, 8, 25), "bore high corner")]
    return s, v


SOLID, VOID = pts()
SECTIONS = [
    {"label": "ring z=7.37", "origin": (0, 0, 7.37), "normal": (0, 0, 1), "perimeter": True, "tol_area": 2.5, "tol_perimeter": 2.5},
    {"label": "ring z=15.13", "origin": (0, 0, 15.13), "normal": (0, 0, 1), "perimeter": True, "tol_area": 2.5, "tol_perimeter": 2.5},
    {"label": "ring z=22.37", "origin": (0, 0, 22.37), "normal": (0, 0, 1), "perimeter": True, "tol_area": 2.0, "tol_perimeter": 2.5},
    {"label": "corner z=7.37", "origin": (0, 0, 7.37), "normal": (0, 0, 1), "u": (1, 0, 0), "window": [8, 8, 22, 22],
     "perimeter": True, "tol_area": 0.5, "tol_perimeter": 0.5},
    {"label": "XZ y=0.37", "origin": (0, 0.37, 0), "normal": (0, -1, 0), "u": (1, 0, 0), "perimeter": True, "tol_area": 0.2, "tol_perimeter": 0.4},
    {"label": "flange z=-1.5", "origin": (0, 0, -1.5), "normal": (0, 0, 1), "perimeter": True, "tol_area": 3.0, "tol_perimeter": 3.0},
]
RAYS = []
for z in (3.0, 7.5, 12.0, 18.0, 25.0, 29.0):
    RAYS.append({"label": f"wall along X z={z}", "origin": (-45, 0.37, z), "dir": (1, 0, 0), "tol": 0.05, "first_hit": True})
for z in (7.5, 15.13, 22.5):
    RAYS.append({"label": f"diagonal z={z}", "origin": (40, 40, z), "dir": (-1, -1, 0), "tol": 0.1, "first_hit": True})
RAYS.append({"label": "down onto the sloped wall", "origin": (17.5, 0.37, 40), "dir": (0, 0, -1), "tol": 0.06, "first_hit": True})
for i in (0, 3):
    x, y = HOLES[i]
    RAYS += ring_rays((x, y, 0), (0, 0, -1), 2.25, 0.06, f"flange hole {i}", first=True)
SURF = [((11.5 + 7 / math.sqrt(2), 11.5 + 7 / math.sqrt(2), 7.5), "outer corner z=7.5", 0.06),
        ((11.5 + 5 / math.sqrt(2), 11.5 + 5 / math.sqrt(2), 7.5), "inner corner z=7.5", 0.06),
        ((7 + 10 / math.sqrt(2), 7 + 10 / math.sqrt(2), 15), "outer corner z=15", 0.06),
        ((0.5 + 13.5 / math.sqrt(2), 0.5 + 13.5 / math.sqrt(2), 30), "outer corner top rim", 0.06),
        ((18.5, 0.37, 7.5), "outer flat z=7.5", 0.05), ((16.5, 0.37, 7.5), "inner flat z=7.5", 0.05),
        ((22, 5, 0), "flange top", 0.05), ((22, 5, -3), "flange bottom", 0.05), ((13, 0.37, 30), "top rim face", 0.05)]
COM_TOL = 0.1
GENUS = 5
COMPONENTS = 1


def _analytic():
    A = lambda s, r: s * s - (4 - math.pi) * r * r  # noqa: E731
    def prismatoid(h, a, b):
        (s0, r0), (s1, r1) = a, b
        return h / 6 * (A(s0, r0) + 4 * A((s0 + s1) / 2, (r0 + r1) / 2) + A(s1, r1))
    outer = prismatoid(15, (40, 4), (34, 10)) + prismatoid(15, (34, 10), (28, 13.5))
    inner = 3 * A(36, 2) + prismatoid(15, (36, 2), (30, 8)) + prismatoid(15, (30, 8), (24, 11.5))
    flange = 3 * (56 * 56 - (4 - math.pi) * 16)
    return outer + flange - inner - 4 * math.pi * 2.25 ** 2 * 3


ANALYTIC = _analytic()

if __name__ == "__main__":
    main(sys.modules[__name__])
