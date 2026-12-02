import math, sys
from _common import *

PART_ID, LEVEL = "17-finned-heatsink", "hard"
FIN_X = [-21, -14, -7, 0, 7, 14, 21]
HOLES = [(21, 21), (-21, 21), (21, -21), (-21, -21)]


def build(shift=0.0, drop=False):
    p = fillet(box(-25, 25, -25, 25, 0, 4).edges().filter_by(Axis.Z), 4)
    for xc in FIN_X:
        p += box(xc - 1, xc + 1, -15, 15, 4, 24)
    if not drop:
        root = [e for e in p.edges() if abs(e.center().Z - 4) < 1e-3 and abs(e.center().X) < 22.5
                and abs(e.center().Y) <= 15.01]
        assert len(root) == 7 * 4, len(root)
        p = fillet(root, 2)
    for i, (x, y) in enumerate(HOLES):
        p -= cyl(1.75, 6, x - (shift if i == 0 else 0), y, -1)
    return p


def pts():
    s, v = [], []
    for i, (x, y) in enumerate(HOLES):
        a, b = hole_pts((x, y, 2), "z", 1.75, label=f"mount hole {i}")
        s += a; v += b
    for xc in FIN_X:
        s += [((xc, 0, 14), f"fin {xc}"), ((xc, 10, 22.5), f"fin top {xc}"),
              ((xc + 1.15, 0, 4.15), f"root fillet +x {xc}"), ((xc - 1.15, 0, 4.15), f"root fillet -x {xc}")]
        v += [((xc, 0, 26), f"above fin {xc}")]
    for xg in (-17.5, -10.5, -3.5, 3.5, 10.5, 17.5):
        v += [((xg, 0, 14), f"gap {xg}"), ((xg, 10, 7), f"gap low {xg}")]
    s += [((0, 20, 2), "base +y"), ((0, -20, 2), "base -y"), ((23.5, 0, 2), "base +x edge"), ((-23.5, 0, 2), "base -x edge")]
    v += [((0, 17, 10), "beyond fin end +y"), ((0, -17, 10), "beyond fin end -y"), ((24.6, 24.6, 2), "outside rounded corner"),
          ((0, 0, -2), "below")]
    return s, v


SOLID, VOID = pts()
A_base = 2500 - (4 - math.pi) * 16
ANALYTIC = A_base * 4 - 4 * math.pi * 1.75**2 * 4 + 7 * 2 * 30 * 20 + 7 * (1 - math.pi / 4) * 4 * (2 * 30 + 2 * 2)

if __name__ == "__main__":
    main(sys.modules[__name__])
