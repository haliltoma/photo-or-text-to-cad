import math, sys
from _common import *

PART_ID, LEVEL = "02-l-bracket", "easy"
BASE_H = [(25, 8), (25, -8)]
WALL_H = [(8, 25), (-8, 25)]  # (y, z)


def build(shift=0.0, drop=False):
    p = box(0, 40, -15, 15, 0, 3) + box(0, 3, -15, 15, 0, 40)
    for i, (x, y) in enumerate(BASE_H):
        x += shift if i == 0 else 0
        p -= cyl(2.5, 5, x, y, -1)
    for i, (y, z) in enumerate(WALL_H):
        if drop and i == 1:
            continue
        p -= Pos(-1, y, z) * Rot(0, 90, 0) * Cylinder(2.5, 5, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return p


SOLID, VOID = merge(
    *[hole_pts((x, y, 1.5), "z", 2.5, label=f"base hole {i}") for i, (x, y) in enumerate(BASE_H)],
    *[hole_pts((1.5, y, z), "x", 2.5, label=f"wall hole {i}") for i, (y, z) in enumerate(WALL_H)],
    ([((20, 0, 1.5), "base mid"), ((36, 12, 1.5), "base far corner"), ((1.5, 0, 33), "wall upper"),
      ((1.5, 12, 8), "wall low corner"), ((2, 0, 2), "inside corner")],
     [((20, 0, 10), "above base"), ((35, 0, 20), "above base far"), ((10, 0, 25), "in front of wall"),
      ((-2, 0, 20), "behind wall"), ((1.5, 0, 41.5), "above wall")]),
)
ANALYTIC = 40 * 30 * 3 + 3 * 30 * 37 - 4 * math.pi * 2.5**2 * 3

if __name__ == "__main__":
    main(sys.modules[__name__])
