import math, sys
from _expert import *

PART_ID, LEVEL = "20-print-in-place-pin", "expert"
P = dict(bore_d=8.6, pin_d=8.0, ax_gap=0.4, pin_dx=0.0, mount_d=3.4, fused=False)
MOUNT = [(15, 0), (-15, 0)]
VARIANTS = {"radial_gap_0p1": {"bore_d": 8.2}, "radial_gap_0p5": {"bore_d": 9.0}, "axial_gap_0p2": {"ax_gap": 0.2},
            "pin_off_centre_0p15": {"pin_dx": 0.15}, "pin_fused_to_block": {"fused": True, "pin_d": 8.6}}
SUBTLE = ["radial_gap_0p1", "radial_gap_0p5", "axial_gap_0p2", "pin_off_centre_0p15"]


def build(shift=0.0, drop=False, **over):
    q = {**P, **over}
    g, x0 = q["ax_gap"], q["pin_dx"]
    blk = box(-20, 20, -15, 15, 0, 10) - cyl(q["bore_d"] / 2, 12, 0, 0, -1)
    for i, (x, y) in enumerate(MOUNT):
        blk -= cyl(q["mount_d"] / 2, 12, x + (shift if i == 0 else 0), y, -1)
    if drop:
        return blk
    pin = cyl(q["pin_d"] / 2, 10 + 2 * g + 4, x0, 0, -g - 2)
    pin += cyl(7, 2, x0, 0, 10 + g) + cyl(7, 2, x0, 0, -g - 2)
    if q["fused"]:
        return blk + pin
    return Compound([blk, pin])


def pts():
    s, v = merge(*[hole_pts((x, y, 5), "z", 1.7, label=f"mount {i}") for i, (x, y) in enumerate(MOUNT)])
    s += [((0, 0, 5), "pin shaft"), ((0, 0, -1.4), "pin flange"), ((0, 0, 11.4), "pin head"), ((5.5, 0, 11.4), "head rim area"),
          ((-5.5, 0, -1.4), "flange rim area"), ((4.9, 0, 5), "block beside bore"), ((-10, 8, 5), "block"), ((0, 10, 5), "block +y"),
          ((10, -8, 2), "block low")]
    v += [((12, 0, 11), "above block +x"), ((-12, 0, 11), "above block -x"), ((12, 0, -1), "below block"),
          ((25, 0, 5), "beyond +x"), ((0, 20, 5), "beyond +y"), ((0, 0, 14), "above head"), ((0, 0, -4), "below flange"),
          ((10, 10, 12), "above block corner")]
    return s, v


SOLID, VOID = pts()
SECTIONS = [
    {"label": "pin/gap/block y=0.37", "origin": (0, 0.37, 0), "normal": (0, -1, 0), "u": (1, 0, 0),
     "window": [2.5, -3.5, 8.0, 13.5], "perimeter": True, "tol_area": 0.5, "tol_perimeter": 0.6},
    {"label": "plan z=5.13", "origin": (0, 0, 5.13), "normal": (0, 0, 1), "perimeter": True, "tol_area": 2.0, "tol_perimeter": 1.0},
]
RAYS = [
    {"label": "across the pin along X z=5", "origin": (-30, 0, 5), "dir": (1, 0, 0), "tol": 0.07, "first_hit": True},
    {"label": "across the pin along Y z=5", "origin": (0, -30, 5), "dir": (0, 1, 0), "tol": 0.07, "first_hit": True},
    {"label": "through head, block, flange x=5.5", "origin": (5.5, 0, 30), "dir": (0, 0, -1), "tol": 0.06, "first_hit": True},
    {"label": "pin axis", "origin": (0, 0, 30), "dir": (0, 0, -1), "tol": 0.06, "first_hit": True},
    {"label": "down the radial gap x=4.15", "origin": (4.15, 0, 30), "dir": (0, 0, -1), "tol": 0.06, "first_hit": True},
    {"label": "down the radial gap x=-4.15", "origin": (-4.15, 0, 30), "dir": (0, 0, -1), "tol": 0.06, "first_hit": True},
]
for i, (x, y) in enumerate(MOUNT):
    RAYS += ring_rays((x, y, 10), (0, 0, -1), 1.7, 0.06, f"mount {i}")
SURF = [((5.0, 0.5, 12.4), "head top", 0.05), ((5.5, 0.5, 10.4), "head underside", 0.05), ((5.5, 0.5, -0.4), "flange top", 0.05),
        ((10, 5, 10), "block top", 0.05), ((4.3 * math.cos(0.65), 4.3 * math.sin(0.65), 5), "bore wall", 0.06),
        ((4.0 * math.cos(0.65), 4.0 * math.sin(0.65), 5), "pin wall", 0.06)]
COM_TOL = None
GENUS = 3
COMPONENTS = 2
ANALYTIC = (40 * 30 * 10 - math.pi * 4.3 ** 2 * 10 - 2 * math.pi * 1.7 ** 2 * 10
            + math.pi * 4 ** 2 * 14.8 + 2 * math.pi * (7 ** 2 - 4 ** 2) * 2)

if __name__ == "__main__":
    main(sys.modules[__name__])
