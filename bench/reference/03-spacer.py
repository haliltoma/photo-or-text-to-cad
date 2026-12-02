import math, sys
from _common import *

PART_ID, LEVEL = "03-spacer", "easy"


def build(shift=0.0, drop=False):
    p = cyl(6, 10)
    if not drop:
        top = [e for e in p.edges() if abs(e.center().Z - 10) < 1e-3 and abs(e.radius - 6) < 1e-3]
        p = chamfer(top, 2)
    p -= cyl(2.5, 12, shift, 0, -1)
    return p


SOLID, VOID = merge(
    hole_pts((0, 0, 5), "z", 2.5, label="bore"),
    ([((4.25, 0, 5), "wall +x"), ((-4.25, 0, 5), "wall -x"), ((0, 4.25, 5), "wall +y"),
      ((5, 0, 8), "below chamfer"), ((5.4, 0, 3), "lower outer wall"), ((0, -3.5, 9), "top face")],
     [((5.5, 0, 9.5), "chamfer void"), ((0, 5.5, 9.5), "chamfer void 2"), ((0, 0, 11), "above"),
      ((7, 0, 5), "outside")]),
)
ANALYTIC = math.pi * (36 - 6.25) * 10 - 2 * math.pi * (6 - 2 / 3) * 2

if __name__ == "__main__":
    main(sys.modules[__name__])
