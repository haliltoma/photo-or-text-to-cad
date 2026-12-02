import math, sys
from _common import *

PART_ID, LEVEL = "14-fluted-knob", "hard"


def build(shift=0.0, drop=False):
    p = cyl(15, 18)
    top = [e for e in p.edges() if abs(e.center().Z - 18) < 1e-3]
    p = fillet(top, 3)
    for loc in PolarLocations(15, 12):
        p -= loc * Pos(0, 0, 9) * Cylinder(1.5, 24)
    dbore = cyl(4, 13, 0, shift, -1) & box(-5, 2.5, -5 + shift, 5 + shift, -1, 12)
    p -= dbore
    if not drop:
        p -= Pos(0, 0, 36.5) * Rot(90, 0, 0) * Sphere(20)
    return p


def pts():
    s, v = [], []
    for k in range(12):
        a = math.radians(30 * k)
        v.append(((14.4 * math.cos(a), 14.4 * math.sin(a), 9), f"flute {k}"))
        b = math.radians(30 * k + 15)
        s.append(((14 * math.cos(b), 14 * math.sin(b), 9), f"land {k}"))
    v += [((0, 0, 6), "D bore axis"), ((-2.4, 0, 6), "D bore -x"), ((0, 2.4, 6), "D bore +y"), ((0, -2.4, 6), "D bore -y"),
          ((1.5, 0, 6), "D bore +x"), ((0, 0, 11), "D bore near end"), ((0, 0, 17.5), "dish"), ((0, 0, 20), "above"),
          ((14.5 * math.cos(math.radians(15)), 14.5 * math.sin(math.radians(15)), 17.5), "outside top fillet"),
          ((0, 0, -2), "below")]
    s += [((3.3, 0, 6), "D flat sliver"), ((5, 0, 6), "around D +x"), ((-5, 0, 6), "around D -x"), ((0, 5, 6), "around D +y"),
          ((0, -5, 6), "around D -y"), ((0, 0, 13), "above D bore"), ((0, 0, 15.5), "under dish"), ((10, 0, 17), "top land"),
          ((0, 10, 17), "top land +y"),
          ((13.5 * math.cos(math.radians(15)), 13.5 * math.sin(math.radians(15)), 16.5), "inside top fillet")]
    return s, v


SOLID, VOID = pts()
ANALYTIC = None

if __name__ == "__main__":
    main(sys.modules[__name__])
