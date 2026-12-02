import math, sys
from _common import *

PART_ID, LEVEL = "04-cable-clip", "easy"


def build(shift=0.0, drop=False):
    ring = cyl(6, 8) - cyl(4, 10, 0, 0, -1)
    if not drop:
        ring -= box(-3, 3, 0, 10, -1, 9)
    tab = box(-10, 10, -16, -5, 0, 3)
    p = ring + tab
    p -= cyl(2, 5, shift, -11, -1)
    return p


def _seg(r, a):  # area of circle of radius r within |x| < a (full strip)
    return 2 * (a * math.sqrt(r * r - a * a) + r * r * math.asin(a / r))


ring_area = math.pi * (36 - 16) - 0.5 * (_seg(6, 3) - _seg(4, 3))  # slot only on the +Y half
seg_below = 36 * math.acos(5 / 6) - 5 * math.sqrt(11)  # outer circle below y = -5
ANALYTIC = ring_area * 8 + 20 * 11 * 3 - math.pi * 4 * 3 - seg_below * 3

SOLID, VOID = merge(
    hole_pts((0, -11, 1.5), "z", 2, label="screw hole"),
    ([((-5, 0, 4), "ring wall -x"), ((5, 0, 4), "ring wall +x"), ((0, -5, 6), "ring wall -y"),
      ((8, -10, 1.5), "tab +x"), ((-8, -10, 1.5), "tab -x"), ((4.5, 3, 4), "ring wall near slot")],
     [((0, 0, 4), "bore"), ((0, 2, 4), "bore +y"), ((0, 5, 4), "slot"), ((0, 5, 7), "slot upper"),
      ((8, -10, 5), "above tab"), ((0, 0, 9.5), "above ring")]),
)

if __name__ == "__main__":
    main(sys.modules[__name__])
