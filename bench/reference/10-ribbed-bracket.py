import math, sys
from _common import *

PART_ID, LEVEL = "10-ribbed-bracket", "medium"
BASE_H = [(22, 8), (-22, 8)]
WALL_H = [(22, 28), (-22, 28)]  # (x, z)
RIB_X = [15, -15]


def build(shift=0.0, drop=False):
    p = box(-30, 30, -20, 20, 0, 4) + box(-30, 30, -20, -16, 4, 40)
    for i, xc in enumerate(RIB_X):
        if drop and i == 1:
            continue
        p += prism([(xc - 1.5, -16, 4), (xc - 1.5, 14, 4), (xc - 1.5, -16, 34)], (3, 0, 0))
    for i, (x, y) in enumerate(BASE_H):
        p -= cyl(2.5, 6, x + (shift if i == 0 else 0), y, -1)
    for x, z in WALL_H:
        p -= Pos(x, -22, z) * Rot(-90, 0, 0) * Cylinder(2.5, 8, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return p


def pts():
    s, v = [], []
    for i, (x, y) in enumerate(BASE_H):
        a, b = hole_pts((x, y, 2), "z", 2.5, label=f"base hole {i}")
        s += a; v += b
    for i, (x, z) in enumerate(WALL_H):
        a, b = hole_pts((x, -18, z), "y", 2.5, label=f"upright hole {i}")
        s += a; v += b
    s += [((0, 0, 2), "base centre"), ((0, -18, 20), "upright"), ((0, -18, 36), "upright top"),
          ((15, -10, 8), "rib 1 low"), ((15, -8, 20), "rib 1 near hypotenuse"), ((-15, -8, 20), "rib 2"),
          ((-15, -10, 8), "rib 2 low"), ((27, 15, 2), "base corner")]
    v += [((0, -5, 10), "between ribs"), ((15, 0, 22), "above rib hypotenuse"), ((-15, 0, 22), "above rib 2 hypotenuse"),
          ((15, 10, 10), "in front of ribs"), ((0, 0, 8), "above base"), ((0, -22, 20), "behind upright"),
          ((10, -10, 30), "beside rib")]
    return s, v


SOLID, VOID = pts()
ANALYTIC = 60 * 40 * 4 + 60 * 4 * 36 + 2 * 3 * (30 * 30 / 2) - 4 * math.pi * 2.5**2 * 4

if __name__ == "__main__":
    main(sys.modules[__name__])
