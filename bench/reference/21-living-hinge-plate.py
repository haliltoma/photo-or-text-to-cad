import math, sys
from _expert import *

PART_ID, LEVEL = "21-living-hinge-plate", "expert"
P = dict(web=0.5, groove_r=1.5, corner_r=3.0, hole_d=4.0)
HOLES = [(20, 10), (-20, 10), (20, -10), (-20, -10)]
VARIANTS = {"web_0p8": {"web": 0.8}, "web_0p3": {"web": 0.3}, "groove_r_1p0": {"groove_r": 1.0}, "corner_r_2": {"corner_r": 2.0}}
SUBTLE = ["web_0p8", "web_0p3", "groove_r_1p0", "corner_r_2"]


def build(shift=0.0, drop=False, **over):
    q = {**P, **over}
    p = fillet(box(-30, 30, -20, 20, 0, 4).edges().filter_by(Axis.Z), q["corner_r"])
    if not drop:
        r, zc = q["groove_r"], q["web"] + q["groove_r"]
        p -= cyl_y(r, -21, 21, 0, zc) + box(-r, r, -21, 21, zc, 5)
    for i, (x, y) in enumerate(HOLES):
        p -= cyl(q["hole_d"] / 2, 6, x + (shift if i == 0 else 0), y, -1)
    return p


def pts():
    s, v = merge(*[hole_pts((x, y, 2), "z", 2.0, label=f"hole {i}") for i, (x, y) in enumerate(HOLES)])
    s += [((15, 5, 2), "plate +x"), ((-15, -5, 2), "plate -x"), ((3.0, 0, 2), "beside groove +x"), ((-3.0, 8, 2), "beside groove -x"),
          ((27, 0, 2), "far +x"), ((-27, 0, 3), "far -x")]
    v += [((0, 0, 3.5), "groove +"), ((0, 10, 3.0), "groove mid"), ((0, -10, 3.5), "groove -"), ((1.0, 0, 3.0), "groove wall"),
          ((0, 0, 6), "above"), ((0, 0, -1), "below"), ((-29.8, -19.8, 2), "rounded corner outside"), ((35, 0, 2), "beyond")]
    return s, v


SOLID, VOID = pts()
SECTIONS = [
    {"label": "XZ y=0.37", "origin": (0, 0.37, 0), "normal": (0, -1, 0), "u": (1, 0, 0), "perimeter": True,
     "tol_area": 0.15, "tol_perimeter": 0.2},
    {"label": "groove window", "origin": (0, 0.37, 0), "normal": (0, -1, 0), "u": (1, 0, 0), "window": [-3, -0.5, 3, 4.5],
     "perimeter": True, "tol_area": 0.12, "tol_perimeter": 0.1},
    {"label": "plan z=3.13", "origin": (0, 0, 3.13), "normal": (0, 0, 1), "perimeter": True, "tol_area": 1.0, "tol_perimeter": 1.5},
]
RAYS = [
    {"label": "web x=0", "origin": (0, 3.3, 20), "dir": (0, 0, -1), "tol": 0.06, "first_hit": True},
    {"label": "groove flank x=1", "origin": (1.0, 3.3, 20), "dir": (0, 0, -1), "tol": 0.06, "first_hit": True},
    {"label": "groove flank x=-1", "origin": (-1.0, 3.3, 20), "dir": (0, 0, -1), "tol": 0.06, "first_hit": True},
    {"label": "plain plate x=5", "origin": (5, 3.3, 20), "dir": (0, 0, -1), "tol": 0.06, "first_hit": True},
    {"label": "slot width z=3", "origin": (-40, 3.3, 3.0), "dir": (1, 0, 0), "tol": 0.06, "first_hit": True},
    {"label": "groove width z=1", "origin": (-40, 3.3, 1.0), "dir": (1, 0, 0), "tol": 0.06, "first_hit": True},
]
for i in (0, 3):
    x, y = HOLES[i]
    RAYS += ring_rays((x, y, 4), (0, 0, -1), 2.0, 0.06, f"hole {i}")
_k = 27 + 3 / math.sqrt(2)
SURF = [((0, 5, 0.5), "groove bottom", 0.05), ((1.0607, 5, 0.9393), "groove flank +", 0.05), ((-1.0607, 5, 0.9393), "groove flank -", 0.05),
        ((1.5, 5, 3.0), "groove wall +", 0.05), ((-1.5, 5, 3.0), "groove wall -", 0.05), ((10, 5, 4.0), "top", 0.05),
        ((-_k, -(17 + 3 / math.sqrt(2)), 2.0), "corner arc mid", 0.05)]
COM_TOL = None
GENUS = 4
COMPONENTS = 1
ANALYTIC = (2400 - 4 * (1 - math.pi / 4) * 9) * 4 - 4 * math.pi * 4 * 4 - 40 * (3 * 2.0 + math.pi * 1.5 ** 2 / 2)

if __name__ == "__main__":
    main(sys.modules[__name__])
