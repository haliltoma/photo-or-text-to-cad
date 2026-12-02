import math, sys
from _common import *

PART_ID, LEVEL = "18-flange-housing", "hard"
BOLT_ANGLES = [60 * k for k in range(6)]
SET_SCREWS = [("x", +1), ("y", +1), ("y", -1)]  # radial drills at 0, 90, 270 degrees, z = 14


def build(shift=0.0, drop=False):
    p = cyl(35, 6) + cyl(20, 28)
    junction = [e for e in p.edges() if abs(e.center().Z - 6) < 1e-3 and e.geom_type == GeomType.CIRCLE and abs(e.radius - 20) < 1e-3]
    assert len(junction) == 1
    p = fillet(junction, 3)
    p -= cyl(11, 40, 0, 0, -5)
    p -= cyl(15, 9, 0, 0, 20)
    for k, a in enumerate(BOLT_ANGLES):
        r = 29 + (shift if k == 0 else 0)
        p -= cyl(2.75, 10, r * math.cos(math.radians(a)), r * math.sin(math.radians(a)), -2)
    for k, (ax, sg) in enumerate(SET_SCREWS):
        if drop and k == 2:
            continue
        drill = Pos(0, 0, 14) * Rot(0, 90, 0) * Pos(0, 0, 9) * Cylinder(1.65, 12, align=(Align.CENTER, Align.CENTER, Align.MIN))
        if ax == "y":
            drill = Rot(0, 0, 90 * sg) * drill
        p -= drill
    return p


def pts():
    s, v = [], []
    for k, a in enumerate(BOLT_ANGLES):
        c, sn = math.cos(math.radians(a)), math.sin(math.radians(a))
        x, y = 29 * c, 29 * sn
        hs, hv = hole_pts((x, y, 3), "z", 2.75, label=f"bolt hole {k}")
        # ring points are axis-aligned in x/y; rotate them into the radial frame for uniform spacing
        s += hs; v += hv
        m = math.radians(a + 30)
        s.append(((32 * math.cos(m), 32 * math.sin(m), 3), f"flange between bolts {k}"))
    for k, ((ax, sg), ang) in enumerate(zip(SET_SCREWS, (0, 90, 270))):
        if ax == "x":
            hs, hv = hole_pts((15.5, 0, 14), "x", 1.65, label=f"set screw {k}")
        else:
            hs, hv = hole_pts((0, 15.5 * sg, 14), "y", 1.65, label=f"set screw {k}")
        s += hs; v += hv
    a30 = math.radians(30)
    s += [((12.7, 12.7, 14), "hub wall 45deg"), ((-17, 0, 9), "hub wall -x"), ((17, 0, 24), "hub above counterbore ring"),
          ((0, -17, 24), "hub top ring -y"), ((13, 0, 19.2), "under counterbore floor"), ((0, 13, 19.2), "under counterbore floor +y"),
          ((20.3 * math.cos(a30), 20.3 * math.sin(a30), 6.3), "fillet fill"), ((-15, 0, 3), "flange inner ring"),
          ((-13, -13, 3), "flange inner ring 2")]
    v += [((0, 0, 14), "bore"), ((0, 0, 3), "bore low"), ((0, 0, 30), "above"), ((13, 0, 24), "counterbore ring"),
          ((0, -13, 24), "counterbore ring -y"), ((13, 0, 20.8), "just above counterbore floor"),
          ((22 * math.cos(a30), 22 * math.sin(a30), 8), "fillet void"), ((25, 0, 10), "outside hub"),
          ((36.5 * math.cos(math.radians(150)), 36.5 * math.sin(math.radians(150)), 3), "outside flange"),
          ((0, 0, -2), "below")]
    return s, v


SOLID, VOID = pts()
# fillet fill: Pappus on the square-minus-quarter-disc region
A_sq, A_q = 9.0, math.pi * 9 / 4
xbar = (A_sq * 21.5 - A_q * (23 - 4 * 3 / (3 * math.pi))) / (A_sq - A_q)
fillet_vol = 2 * math.pi * xbar * (A_sq - A_q)
ANALYTIC = (math.pi * (35**2 * 6 + 20**2 * 22) + fillet_vol - math.pi * 121 * 28 - math.pi * (225 - 121) * 8
            - 6 * math.pi * 2.75**2 * 6 - 3 * math.pi * 1.65**2 * 9)

if __name__ == "__main__":
    main(sys.modules[__name__])
