import math, sys
from _common import *

PART_ID, LEVEL = "07-enclosure-base", "medium"
BOSSES = [(22, 12), (-22, 12), (22, -12), (-22, -12)]


def build(shift=0.0, drop=False):
    outer = fillet(box(-30, 30, -20, 20, 0, 25).edges().filter_by(Axis.Z), 4)
    inner = fillet(box(-28, 28, -18, 18, 2, 26).edges().filter_by(Axis.Z), 2)
    p = outer - inner
    p -= box(27, 31, -6, 6, 10, 16)  # port through the +X wall
    for x, y in BOSSES:
        p += cyl(3, 10.5, x, y, 1.5)
    for i, (x, y) in enumerate(BOSSES):
        if drop and i == 3:
            continue
        p -= cyl(1.25, 9, x + (shift if i == 0 else 0), y, 4)
    return p


def pts():
    s, v = [], []
    for i, (x, y) in enumerate(BOSSES):
        a, b = hole_pts((x, y, 8), "z", 1.25, ring_void=False, label=f"boss hole {i}")
        s += a; v += b
        v += [((x, y, 5), f"boss hole bottom {i}"), ((x, y, 11.2), f"boss hole top {i}")]
        s += [((x, y, 3), f"boss under hole {i}")]
    s += [((0, 0, 1), "floor"), ((29, 0, 5), "wall below port"), ((29, 0, 20), "wall above port"),
          ((29, 9, 13), "wall beside port"), ((0, 19, 12), "wall +y"), ((0, -19, 12), "wall -y"),
          ((-29, 0, 13), "wall -x (no port)"), ((28.2, 17.4, 12), "corner wall")]
    v += [((0, 0, 10), "cavity"), ((0, 0, 20), "cavity high"), ((0, 0, 26), "above"), ((29, 0, 13), "port"),
          ((29, 4.8, 11), "port corner"), ((-31, 0, 10), "outside"), ((29.5, 19.5, 12), "outside corner"),
          ((27, 17, 12), "cavity corner")]
    return s, v


SOLID, VOID = pts()
A_o = 60 * 40 - (4 - math.pi) * 16
A_i = 56 * 36 - (4 - math.pi) * 4
ANALYTIC = (A_o * 2 + (A_o - A_i) * 23 - 12 * 6 * 2
            + 4 * (math.pi * 9 * 2 + math.pi * (9 - 1.5625) * 8))

if __name__ == "__main__":
    main(sys.modules[__name__])
