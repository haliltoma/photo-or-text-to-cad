import math, sys
from _common import *

PART_ID, LEVEL = "12-offset-funnel", "medium"


def build(shift=0.0, drop=False):
    p = loft([Circle(15), Pos(0, 10, 25) * Circle(8)], ruled=True)
    if not drop:
        p -= cyl(3, 30, shift, 8, -2)
    return p


SOLID, VOID = merge(
    hole_pts((0, 8, 12), "z", 3, label="bore"),
    ([((12, 0, 2), "base +x"), ((-12, 0, 2), "base -x"), ((0, -10, 2), "base -y"), ((6, 12, 22), "top body"),
      ((0, 16, 24), "top +y side"), ((0, 14, 12), "mid body +y")],
     [((0, -2, 24), "offset: empty at top -y"), ((0, -8, 12), "offset: empty mid -y"), ((0, 8, 20), "bore upper"),
      ((0, 10, 27), "above"), ((0, 0, -2), "below"), ((0, 24, 12), "far +y")]),
)
ANALYTIC = math.pi * 25 / 3 * (225 + 120 + 64) - math.pi * 9 * 25

if __name__ == "__main__":
    main(sys.modules[__name__])
