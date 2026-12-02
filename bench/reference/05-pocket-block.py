import math, sys
from _common import *

PART_ID, LEVEL = "05-pocket-block", "easy"
HOLES = [(16.5, 9), (-16.5, 9), (16.5, -9), (-16.5, -9)]


def build(shift=0.0, drop=False):
    p = box(-20, 20, -15, 15, 0, 12)
    if not drop:
        pocket = fillet(box(-12, 12, -7, 7, 4, 13).edges().filter_by(Axis.Z), 2)
        p -= pocket
    for i, (x, y) in enumerate(HOLES):
        p -= cyl(2, 14, x + (shift if i == 0 else 0), y, -1)
    return p


SOLID, VOID = merge(
    *[hole_pts((x, y, 6), "z", 2, label=f"hole {i}") for i, (x, y) in enumerate(HOLES)],
    ([((0, 0, 2), "under pocket"), ((-16, 0, 8), "side wall -x"), ((16, 0, 8), "side wall +x"),
      ((0, 11, 8), "side wall +y"), ((0, -11, 8), "side wall -y"), ((11.9, 6.9, 8), "pocket corner fill"),
      ((-11.9, -6.9, 8), "pocket corner fill 2")],
     [((0, 0, 8), "pocket centre"), ((6, 3, 10), "pocket"), ((-6, -3, 6), "pocket low"),
      ((10.8, 5.8, 8), "pocket near corner"), ((0, 0, 14), "above block")]),
)
ANALYTIC = 40 * 30 * 12 - (24 * 14 - (4 - math.pi) * 4) * 8 - 4 * math.pi * 4 * 12

if __name__ == "__main__":
    main(sys.modules[__name__])
