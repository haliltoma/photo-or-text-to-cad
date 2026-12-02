import math, sys
from _common import *

PART_ID, LEVEL = "16-handle-sweep", "hard"
FEET = [(30, [21, 39]), (-30, [-21, -39])]


def build(shift=0.0, drop=False):
    q = 10 * math.sqrt(0.5)
    with BuildLine() as path:
        Line((-30, 0, 0), (-30, 0, 15))
        ThreePointArc((-30, 0, 15), (-20 - q, 0, 15 + q), (-20, 0, 25))
        Line((-20, 0, 25), (20, 0, 25))
        ThreePointArc((20, 0, 25), (20 + q, 0, 15 + q), (30, 0, 15))
        Line((30, 0, 15), (30, 0, 0))
    p = sweep(Pos(-30, 0, 0) * Circle(4), path=path.wire())
    for xc, _ in FEET:
        p += box(xc - 15, xc + 15, -7, 7, 0, 3)
    k = 0
    for xc, hs in FEET:
        for hx in hs:
            if not (drop and k == 3):
                p -= cyl(2, 5, hx + (shift if k == 0 else 0), 0, -1)
            k += 1
    return p


def pts():
    s, v = [], []
    k = 0
    for xc, hs in FEET:
        for hx in hs:
            a, b = hole_pts((hx, 0, 1.5), "z", 2, label=f"foot hole {k}")
            s += a; v += b; k += 1
    c45 = 10 * math.sqrt(0.5)
    s += [((-30, 0, 10), "tube left leg"), ((30, 0, 10), "tube right leg"), ((0, 0, 25), "tube top"), ((0, 0, 22.2), "tube top inner"),
          ((-20 - c45, 0, 15 + c45), "tube left bend"), ((20 + c45, 0, 15 + c45), "tube right bend"),
          ((-43, 0, 1.5), "foot left"), ((43, 4, 1.5), "foot right"), ((-30, 5.5, 1.5), "foot beside tube")]
    v += [((0, 0, 18), "under bridge"), ((0, 0, 10), "between legs"), ((0, 0, 31), "above bridge"),
          ((-22, 0, 17), "inside left bend"), ((22, 0, 17), "inside right bend"),
          ((-20 - 17 * math.sqrt(0.5), 0, 15 + 17 * math.sqrt(0.5)), "outside left bend"),
          ((20 + 17 * math.sqrt(0.5), 0, 15 + 17 * math.sqrt(0.5)), "outside right bend"),
          ((-43, 0, 5), "above foot"), ((0, 6, 1.5), "beside tube y"), ((-30, 0, -2), "below")]
    return s, v


SOLID, VOID = pts()
L = 70 + 10 * math.pi
ANALYTIC = math.pi * 16 * L + 2 * 30 * 14 * 3 - 2 * math.pi * 16 * 3 - 4 * math.pi * 4 * 3

if __name__ == "__main__":
    main(sys.modules[__name__])
