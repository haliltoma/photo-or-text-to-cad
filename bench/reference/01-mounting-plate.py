import math, sys
from build123d import *
from _common import *

PART_ID, LEVEL = "01-mounting-plate", "easy"
HOLES = [(32, 17), (-32, 17), (32, -17), (-32, -17)]


def build(shift=0.0, drop=False):
    plate = Box(80, 50, 4, align=(Align.CENTER, Align.CENTER, Align.MIN))
    plate = fillet(plate.edges().filter_by(Axis.Z), 5)
    for i, (x, y) in enumerate(HOLES):
        if drop and i == 3:
            continue
        x += shift if i == 0 else 0
        plate -= Pos(x, y, -1) * Cylinder(2.5, 6, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return plate


SOLID, VOID = merge(
    *[hole_pts((x, y, 2), "z", 2.5, label=f"hole {i}") for i, (x, y) in enumerate(HOLES)],
    ([((0, 0, 2), "plate centre"), ((38, 22, 2), "inside corner arc"), ((-38, -22, 2), "inside corner arc 2"),
      ((0, 20, 2), "mid edge strip")],
     [((39, 24, 2), "outside corner arc"), ((-39, -24, 2), "outside corner arc 2"), ((0, 0, 5), "above plate")]),
)
r, t = 5, 4
ANALYTIC = 80 * 50 * t - 4 * (r * r - math.pi * r * r / 4) * t - 4 * math.pi * 2.5**2 * t

if __name__ == "__main__":
    main(sys.modules[__name__])
