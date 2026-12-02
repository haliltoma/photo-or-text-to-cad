import math, sys
from _common import *

PART_ID, LEVEL = "13-vented-enclosure", "hard"
BOSSES = [(24, 14), (-24, 14), (24, -14), (-24, -14)]
SLOT_X = [-20, -12, -4, 4, 12, 20]


def shell_box(x, y, z0, z1, rv, rb):
    b = fillet(box(-x, x, -y, y, z0, z1).edges().filter_by(Axis.Z), rv)
    bottom = [e for e in b.edges() if abs(e.center().Z - z0) < 1e-3 and abs(e.bounding_box().size.Z) < 1e-3]
    return fillet(bottom, rb)


def build(shift=0.0, drop=False):
    p = shell_box(35, 25, 0, 30, 5, 3) - shell_box(33, 23, 2, 31, 3, 1)
    for x, y in BOSSES:
        p += cyl(3.5, 12.5, x, y, 1.5)
    for i, (x, y) in enumerate(BOSSES):
        p -= cyl(1.4, 11, x + (shift if i == 0 else 0), y, 4)
    if not drop:
        for x in SLOT_X:
            p -= box(x - 1, x + 1, 21, 26, 9, 21)
    return p


def pts():
    s, v = [], []
    for i, (x, y) in enumerate(BOSSES):
        a, b = hole_pts((x, y, 9), "z", 1.4, label=f"boss hole {i}")
        s += a; v += b
        v += [((x, y, 5), f"boss hole bottom {i}"), ((x, y, 13), f"boss hole top {i}")]
        s += [((x, y, 3), f"boss under hole {i}")]
    for x in SLOT_X:
        v += [((x, 24, 15), f"slot {x}"), ((x, 24, 10), f"slot {x} low"), ((x, 24, 20), f"slot {x} high")]
    s += [((-16, 24, 15), "between slots"), ((0, 24, 15), "between slots mid"), ((4, 24, 22), "above slot"),
          ((4, 24, 8), "below slot"), ((24, 24, 15), "beyond last slot"),
          ((0, 0, 1), "floor"), ((34, 0, 15), "wall +x"), ((-34, 0, 15), "wall -x"), ((0, -24, 15), "wall -y (no vents)"),
          ((33.41, 0, 1.59), "bottom fillet wall"), ((32.83, 22.83, 15), "vertical corner wall")]
    v += [((0, 0, 10), "cavity"), ((0, 0, 31.5), "above"), ((34.8, 0, 0.4), "outside bottom fillet"),
          ((34.5, 24.5, 15), "outside vertical corner"), ((31, 21, 15), "cavity corner"), ((0, 0, 20), "cavity high")]
    return s, v


SOLID, VOID = pts()
ANALYTIC = None

if __name__ == "__main__":
    main(sys.modules[__name__])
