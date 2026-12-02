import math, sys
from _common import *

PART_ID, LEVEL = "15-phone-stand", "hard"
PROFILE = [(0, 0), (90, 0), (90, 14), (80, 14), (80, 6), (30, 6), (10, 60), (0, 60)]  # (y, z)


def build(shift=0.0, drop=False):
    p = prism([(-35, y, z) for y, z in PROFILE], (70, 0, 0))
    corners = [e for e in p.edges() if abs(abs(e.center().X) - 35) < 1e-3 and abs(e.center().Y - 90) < 1e-3
               and abs(e.length - 14) < 1e-3]
    assert len(corners) == 2
    p = fillet(corners, 5)
    if not drop:
        p -= box(-7 + shift, 7 + shift, 45, 65, -1, 7)
    return p


SOLID = [((0, 75, 3), "ledge floor"), ((0, 10, 30), "backrest body"), ((0, 5, 58), "backrest top"), ((0, 5, 50), "backrest mid"),
         ((0, 85, 10), "front lip"), ((20, 85, 7), "front lip 2"), ((10, 55, 3), "beside slot +x"),
         ((-10, 55, 3), "beside slot -x"), ((0, 42, 3), "before slot"), ((0, 68, 3), "after slot"),
         ((33, 88, 7), "front corner fill"), ((-33, 88, 7), "front corner fill 2"), ((0, 20, 3), "base under backrest")]
VOID = [((0, 55, 3), "slot"), ((5.5, 50, 3), "slot +x edge"), ((-5.5, 60, 3), "slot -x edge"), ((5.5, 60, 3), "slot +x edge 2"),
        ((-5.5, 50, 3), "slot -x edge 2"), ((0, 47, 3), "slot near start"), ((0, 63, 3), "slot near end"),
        ((0, 30, 30), "in front of backrest low"), ((0, 25, 50), "in front of backrest high"), ((0, 60, 10), "above ledge"),
        ((0, 75, 8), "ledge behind lip"), ((0, 5, 62), "above backrest"), ((0, -3, 30), "behind backrest"),
        ((34.5, 89.5, 7), "outside front corner"), ((-34.5, 89.5, 7), "outside front corner 2")]
area = 0.5 * abs(sum(PROFILE[i][0] * PROFILE[(i + 1) % 8][1] - PROFILE[(i + 1) % 8][0] * PROFILE[i][1] for i in range(8)))
ANALYTIC = area * 70 - 14 * 20 * 6 - 2 * (1 - math.pi / 4) * 25 * 14

if __name__ == "__main__":
    main(sys.modules[__name__])
