import math, sys
from _common import *

PART_ID, LEVEL = "06-countersunk-plate", "easy"
HOLES = [(24, 14), (-24, 14), (24, -14), (-24, -14)]


def build(shift=0.0, drop=False):
    p = box(-30, 30, -20, 20, 0, 6)
    for i, (x, y) in enumerate(HOLES):
        x += shift if i == 0 else 0
        p -= cyl(2.25, 8, x, y, -1)
        if not (drop and i == 3):
            p -= Pos(x, y, 3.75) * Cone(2.25, 5.5, 3.25, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return p


def pts():
    s, v = [], []
    for i, (x, y) in enumerate(HOLES):
        a, b = hole_pts((x, y, 2), "z", 2.25, label=f"bore {i}")
        s += a; v += b
        v.append(((x - math.copysign(3.0, x), y, 5.9), f"cone void {i}"))
        s += [((x - math.copysign(4.5, x), y, 4.5), f"cone flank {i}"), ((x, y + 3.5, 3.0), f"under cone {i}"),
              ((x - math.copysign(5.5, x), y, 5.4), f"top face beside cone {i}")]
    s += [((0, 0, 3), "plate centre"), ((0, 17, 3), "plate +y strip"), ((0, -17, 3), "plate -y strip"), ((27, 0, 3), "plate +x strip")]
    v += [((0, 0, 8), "above plate"), ((0, 0, -2), "below plate")]
    return s, v


SOLID, VOID = pts()
h = 2.25
frustum = math.pi * h / 3 * (2.25**2 + 2.25 * 4.5 + 4.5**2)
per_hole = math.pi * 2.25**2 * 6 + frustum - math.pi * 2.25**2 * h
ANALYTIC = 60 * 40 * 6 - 4 * per_hole

if __name__ == "__main__":
    main(sys.modules[__name__])
