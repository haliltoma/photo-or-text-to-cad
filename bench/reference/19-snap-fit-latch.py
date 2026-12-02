import math, sys
from _expert import *

PART_ID, LEVEL = "19-snap-fit-latch", "expert"
P = dict(beam_t=2.0, root_r=1.0, hook_z0=18.0, hole_d=4.0)
HOLES = [(18, 0), (-18, 0)]
VARIANTS = {"beam_t_2p4": {"beam_t": 2.4}, "root_r_2": {"root_r": 2.0},
            "hook_low": {"hook_z0": 17.2}, "hole_d_4p4": {"hole_d": 4.4}}
SUBTLE = ["beam_t_2p4", "root_r_2", "hook_low", "hole_d_4p4"]


def build(shift=0.0, drop=False, **over):
    q = {**P, **over}
    h, r, z0 = q["beam_t"] / 2, q["root_r"], q["hook_z0"]
    p = box(-25, 25, -15, 15, 0, 5) + box(-h, h, -5, 5, 5, 21)
    if not drop:
        p += prism([(h, -5, z0), (h + 1.5, -5, z0), (h + 1.5, -5, z0 + 1), (h, -5, 21)], (0, 10, 0))
    p += box(-h - r, -h, -5, 5, 5, 5 + r) - cyl_y(r, -6, 6, -h - r, 5 + r)
    p += box(h, h + r, -5, 5, 5, 5 + r) - cyl_y(r, -6, 6, h + r, 5 + r)
    for i, (x, y) in enumerate(HOLES):
        p -= cyl(q["hole_d"] / 2, 7, x + (shift if i == 0 else 0), y, -1)
    return p


def pts():
    s, v = merge(*[hole_pts((x, y, 2.5), "z", 2.0, label=f"hole {i}") for i, (x, y) in enumerate(HOLES)])
    s += [((0, 10, 2.5), "plate"), ((0, 0, 12), "beam mid"), ((0, 0, 19.5), "beam upper"), ((1.75, 0, 18.55), "hook body"),
          ((-10, -8, 2.5), "plate corner area"), ((0, 3.5, 8), "beam side edge")]
    v += [((10, 0, 10), "right of beam"), ((-10, 0, 10), "left of beam"), ((1.6, 0, 10), "beside beam +x"),
          ((-1.6, 0, 10), "beside beam -x"), ((0, 0, 25), "above beam"), ((2.0, 0, 16), "under hook"),
          ((0, 5.6, 12), "beside beam +y"), ((0, 0, -1), "below plate")]
    return s, v


SOLID, VOID = pts()
SECTIONS = [
    {"label": "beam cross-section z=12.37", "origin": (0, 0, 12.37), "normal": (0, 0, 1), "perimeter": True,
     "tol_area": 0.3, "tol_perimeter": 0.3},
    {"label": "root fillets y=0.37", "origin": (0, 0.37, 0), "normal": (0, -1, 0), "u": (1, 0, 0),
     "window": [-3.5, 4.5, 3.5, 7.5], "perimeter": True, "tol_area": 0.12, "tol_perimeter": 0.15},
    {"label": "hook y=0.37", "origin": (0, 0.37, 0), "normal": (0, -1, 0), "u": (1, 0, 0),
     "window": [-1.5, 16.5, 4.0, 22.0], "perimeter": True, "tol_area": 0.12, "tol_perimeter": 0.15},
]
RAYS = [
    {"label": "beam thickness z=12", "origin": (-30, 0.5, 12), "dir": (1, 0, 0), "tol": 0.06, "first_hit": True},
    {"label": "hook level z=18.5", "origin": (-30, 0.5, 18.5), "dir": (1, 0, 0), "tol": 0.06, "first_hit": True},
    {"label": "ramp over hook", "origin": (1.75, 0.5, 40), "dir": (0, 0, -1), "tol": 0.06, "first_hit": True},
    {"label": "beam top", "origin": (0, 0.5, 40), "dir": (0, 0, -1), "tol": 0.06, "first_hit": True},
]
for i, (x, y) in enumerate(HOLES):
    RAYS += ring_rays((x, y, 5), (0, 0, -1), 2.0, 0.06, f"hole {i}")
SURF = [((-1.2929, 0.5, 5.2929), "left root fillet mid", 0.05), ((1.2929, 0.5, 5.2929), "right root fillet mid", 0.05),
        ((1.75, 0.5, 20.0), "ramp mid", 0.05), ((1.75, 0.5, 18.0), "catch face", 0.05), ((2.5, 0.5, 18.5), "hook tip face", 0.05),
        ((0, 0.5, 21.0), "beam top", 0.05)]
COM_TOL = None
GENUS = 2
COMPONENTS = 1
ANALYTIC = 50 * 30 * 5 - 2 * math.pi * 4 * 5 + 2 * 10 * 16 + 3.0 * 10 + 2 * (1 - math.pi / 4) * 10

if __name__ == "__main__":
    main(sys.modules[__name__])
