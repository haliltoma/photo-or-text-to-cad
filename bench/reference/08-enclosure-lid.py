import math, sys
from _common import *

PART_ID, LEVEL = "08-enclosure-lid", "medium"
HOLES = [(22, 12), (-22, 12), (22, -12), (-22, -12)]
SLOT_Y = [-6, 0, 6]


def rrect(x0, x1, y0, y1, z0, z1, r):
    return fillet(box(x0, x1, y0, y1, z0, z1).edges().filter_by(Axis.Z), r)


def build(shift=0.0, drop=False):
    p = rrect(-30, 30, -20, 20, 0, 2, 4)
    lip = rrect(-27.8, 27.8, -17.8, 17.8, 1.5, 5, 1.8) - rrect(-26.6, 26.6, -16.6, 16.6, 1, 6, 0.6)
    p += lip
    for i, (x, y) in enumerate(HOLES):
        p -= cyl(1.6, 4, x + (shift if i == 0 else 0), y, -1)
    if not drop:
        for y in SLOT_Y:
            p -= box(-10, 10, y - 1, y + 1, -1, 3)
    return p


def pts():
    s, v = [], []
    for i, (x, y) in enumerate(HOLES):
        a, b = hole_pts((x, y, 1), "z", 1.6, label=f"screw hole {i}")
        s += a; v += b
    for y in SLOT_Y:
        v += [((0, y, 1), f"slot {y}"), ((9, y, 1), f"slot {y} end +"), ((-9, y, 1), f"slot {y} end -")]
    s += [((0, -3, 1), "between slots"), ((0, 3, 1), "between slots 2"), ((12, 0, 1), "beyond slot end"),
          ((-12, 0, 1), "beyond slot end 2"), ((0, 18.5, 1), "plate outer strip"), ((0, 17.2, 3.5), "lip +y"),
          ((0, -17.2, 3.5), "lip -y"), ((27.2, 0, 3.5), "lip +x"), ((-27.2, 0, 3.5), "lip -x")]
    v += [((0, 12, 3.5), "inside lip"), ((29, 0, 3.5), "outside lip +x"), ((0, 19, 3.5), "outside lip +y"),
          ((0, 0, 6), "above"), ((-29, 0, 3.5), "outside lip -x")]
    return s, v


SOLID, VOID = pts()
A_plate = 60 * 40 - (4 - math.pi) * 16
A_lip = (55.6 * 35.6 - (4 - math.pi) * 1.8**2) - (53.2 * 33.2 - (4 - math.pi) * 0.6**2)
ANALYTIC = A_plate * 2 + A_lip * 3 - 4 * math.pi * 1.6**2 * 2 - 3 * 20 * 2 * 2

if __name__ == "__main__":
    main(sys.modules[__name__])
