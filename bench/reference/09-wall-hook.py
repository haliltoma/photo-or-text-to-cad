import math, sys
from _common import *

PART_ID, LEVEL = "09-wall-hook", "medium"
HOLES_Z = [12, 32]


def build(shift=0.0, drop=False):
    p = box(0, 4, -10, 10, 0, 40) + box(4, 32, -10, 10, 0, 5) + box(26, 32, -10, 10, 5, 20)
    for cx, cz in ((4, 5), (26, 5)):
        edges = [e for e in p.edges() if abs(e.center().X - cx) < 1e-3 and abs(e.center().Z - cz) < 1e-3
                 and abs(e.length - 20) < 1e-3]
        assert len(edges) == 1, edges
        p = fillet(edges, 4)
    for i, z in enumerate(HOLES_Z):
        if drop and i == 1:
            continue
        p -= Pos(-1, shift if i == 0 else 0, z) * Rot(0, 90, 0) * Cylinder(2, 6, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return p


def pts():
    s, v = [], []
    for i, z in enumerate(HOLES_Z):
        a, b = hole_pts((2, 0, z), "x", 2, label=f"hole {i}")
        s += a; v += b
    s += [((2, 0, 22), "plate between holes"), ((2, 0, 37), "plate top"), ((15, 0, 2.5), "arm mid"),
          ((29, 0, 12), "tip"), ((29, 0, 2), "arm/tip root"), ((4.7, 0, 5.7), "fillet fill 1"),
          ((25.3, 0, 5.7), "fillet fill 2")]
    v += [((15, 0, 10), "above arm"), ((34, 0, 10), "beyond tip"), ((29, 0, 22), "above tip"),
          ((-2, 0, 20), "behind plate"), ((15, 12, 2.5), "beside arm"), ((7, 0, 8), "fillet void 1"),
          ((23, 0, 8), "fillet void 2"), ((15, 0, -2), "below arm")]
    return s, v


SOLID, VOID = pts()
area = 4 * 40 + 28 * 5 + 6 * 15 + 2 * (1 - math.pi / 4) * 16
ANALYTIC = area * 20 - 2 * math.pi * 4 * 4

if __name__ == "__main__":
    main(sys.modules[__name__])
