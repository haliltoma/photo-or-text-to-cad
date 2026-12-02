import math, sys
from _common import *

PART_ID, LEVEL = "11-pipe-adapter", "medium"


def build(shift=0.0, drop=False):
    p = cyl(14, 12) + Pos(0, 0, 12) * Cone(14, 9, 10, align=CCM) + cyl(9, 12.5, 0, 0, 21.5)
    p -= cyl(6, 40, 0, 0, -3)
    p -= cyl(9, 11, 0, 0, -3)  # counterbore, floor at z = 8
    if not drop:
        gz = 28 + shift
        p -= cyl(10, 2, 0, 0, gz) - cyl(7.5, 2, 0, 0, gz)
    return p


SOLID, VOID = merge(
    hole_pts((0, 0, 20), "z", 6, label="bore"),
    ([((11.5, 0, 4), "lower wall"), ((0, -11.5, 4), "lower wall -y"), ((10, 0, 10), "wall above counterbore"),
      ((9, 0, 17), "cone wall"), ((7.5, 0, 32), "top wall"), ((0, 7.5, 25), "top wall below groove"),
      ((6.75, 0, 29), "groove floor material"), ((7, 0, 8.8), "above counterbore ceiling"),
      ((0, -8, 26), "below groove")],
     [((0, 0, 30), "bore top"), ((0, 0, 4), "counterbore centre"), ((7, 0, 4), "counterbore annulus"),
      ((7, 0, 7.2), "just under counterbore ceiling"), ((13, 0, 17), "outside cone"), ((12, 0, 30), "outside top"),
      ((8.25, 0, 29), "groove"), ((0, -8.25, 29), "groove -y"), ((0, 0, 36), "above"), ((17, 0, 5), "outside base")]),
)
ANALYTIC = (math.pi * 196 * 12 + math.pi * 10 / 3 * (196 + 126 + 81) + math.pi * 81 * 12
            - math.pi * 36 * 34 - math.pi * (81 - 36) * 8 - math.pi * (81 - 56.25) * 2)

if __name__ == "__main__":
    main(sys.modules[__name__])
