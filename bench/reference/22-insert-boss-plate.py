import math, sys
from _expert import *

PART_ID, LEVEL = "22-insert-boss-plate", "expert"
P = dict(insert_d=4.2, insert_depth=6.0, screw_d=2.5, fillet_r=1.5)
CORNER = [(25, 15), (-25, 15), (25, -15), (-25, -15)]
A, B = -15.0, 15.0  # boss X positions
VARIANTS = {"insert_d_4p6": {"insert_d": 4.6}, "insert_deeper_0p4": {"insert_depth": 6.4}, "screw_d_2p9": {"screw_d": 2.9},
            "no_root_fillet": {"fillet_r": 0.0}, "insert_shallow_1p0": {"insert_depth": 5.0}}
SUBTLE = ["insert_d_4p6", "insert_deeper_0p4", "screw_d_2p9", "no_root_fillet"]


def build(shift=0.0, drop=False, **over):
    q = {**P, **over}
    p = box(-30, 30, -20, 20, 0, 3) + cyl(4.5, 10, A, 0, 3) + cyl(4.5, 10, B, 0, 3)
    if q["fillet_r"] > 0:
        edges = [e for e in p.edges() if e.geom_type == GeomType.CIRCLE and abs(e.radius - 4.5) < 1e-6 and abs(e.center().Z - 3) < 1e-6]
        assert len(edges) == 2
        p = fillet(edges, q["fillet_r"])
    for x, y in CORNER:
        p -= cyl(1.7, 5, x, y, -1)
    if not drop:
        r = q["insert_d"] / 2
        z_floor = 13 - q["insert_depth"]
        p -= cyl(r, q["insert_depth"] + 0.1, A, 0, z_floor)
        p -= Pos(A, 0, 12.6) * Cone(r, r + 0.5, 0.5, align=CCM)
        p -= cyl(1.25, 2.1, A, 0, z_floor - 2)
    p -= cyl(q["screw_d"] / 2, 8.1, B + shift, 0, 5)
    return p


def small_hole_pts(cx, cy, z, label, r_in, r_out):
    """Hole ring points for a hole too small for hole_pts (keeps >= 0.5 mm from the wall)."""
    d = [(1, 0), (-1, 0), (0, 1), (0, -1)]
    return ([((cx + r_out * a, cy + r_out * b, z), f"{label} rim {k}") for k, (a, b) in enumerate(d)],
            [((cx, cy, z), f"{label} axis")] + [((cx + r_in * a, cy + r_in * b, z), f"{label} inner {k}") for k, (a, b) in enumerate(d)])


def pts():
    s, v = merge(*[hole_pts((x, y, 1.5), "z", 1.7, label=f"corner {i}") for i, (x, y) in enumerate(CORNER)],
                 hole_pts((A, 0, 10), "z", 2.1, label="insert pocket"), small_hole_pts(B, 0, 10, "screw pilot", 0.6, 1.85))
    s += [((0, 0, 1.5), "plate centre"), ((A + 3.5, 0, 10), "boss A wall +x"), ((A - 3.5, 0, 10), "boss A wall -x"),
          ((A, 3.5, 10), "boss A wall +y"), ((A, 0, 4.0), "under pilot A"), ((B - 3.0, 0, 10), "boss B wall -x"),
          ((B, 3.0, 12), "boss B wall +y"), ((B, 0, 4.0), "under pilot B"), ((28, 0, 1.5), "plate edge")]
    v += [((A, 0, 6.0), "pilot A"), ((A, 0, 12.0), "pocket top"), ((0, 0, 14), "above"), ((0, 0, 8), "between bosses"),
          ((A + 5.5, 0, 6), "beside boss A"), ((B - 5.5, 0, 6), "beside boss B"), ((-35, 0, 1.5), "beyond"), ((0, 0, -1), "below")]
    return s, v


SOLID, VOID = pts()
SECTIONS = [
    {"label": "boss A ring z=10.13", "origin": (0, 0, 10.13), "normal": (0, 0, 1), "u": (1, 0, 0), "window": [-20, -5, -10, 5],
     "perimeter": True, "tol_area": 0.6, "tol_perimeter": 0.5},
    {"label": "boss B ring z=10.13", "origin": (0, 0, 10.13), "normal": (0, 0, 1), "u": (1, 0, 0), "window": [10, -5, 20, 5],
     "perimeter": True, "tol_area": 0.6, "tol_perimeter": 0.5},
    {"label": "boss A fillet zone z=3.6", "origin": (0, 0, 3.6), "normal": (0, 0, 1), "u": (1, 0, 0), "window": [-20, -5.5, -10, 5.5],
     "perimeter": True, "tol_area": 1.0, "tol_perimeter": 0.5},
    {"label": "boss A profile y=0.37", "origin": (0, 0.37, 0), "normal": (0, -1, 0), "u": (1, 0, 0), "window": [-21, 2, -9, 14],
     "perimeter": True, "tol_area": 0.7, "tol_perimeter": 0.5},
]
RAYS = [
    {"label": "pocket floor r=1.95", "origin": (A + 1.95, 0, 30), "dir": (0, 0, -1), "tol": 0.06, "first_hit": True},
    {"label": "pocket floor r=1.4", "origin": (A + 1.4, 0, 30), "dir": (0, 0, -1), "tol": 0.06, "first_hit": True},
    {"label": "pocket wall r=2.25", "origin": (A + 2.25, 0, 30), "dir": (0, 0, -1), "tol": 0.06, "first_hit": True},
    {"label": "pilot A axis", "origin": (A, 0, 30), "dir": (0, 0, -1), "tol": 0.06, "first_hit": True},
    {"label": "pilot B r=1.1", "origin": (B + 1.1, 0, 30), "dir": (0, 0, -1), "tol": 0.06, "first_hit": True},
    {"label": "pilot B r=1.4", "origin": (B + 1.4, 0, 30), "dir": (0, 0, -1), "tol": 0.06, "first_hit": True},
    {"label": "fillet scan r=5.1", "origin": (A + 5.1, 0.4, 30), "dir": (0, 0, -1), "tol": 0.06, "first_hit": True},
    {"label": "fillet scan r=5.6", "origin": (A - 5.6, 0.4, 30), "dir": (0, 0, -1), "tol": 0.06, "first_hit": True},
    {"label": "boss top r=4", "origin": (B + 4.0, 0.4, 30), "dir": (0, 0, -1), "tol": 0.06, "first_hit": True},
]
for i in (0, 3):
    x, y = CORNER[i]
    RAYS += ring_rays((x, y, 3), (0, 0, -1), 1.7, 0.06, f"corner {i}")
_a = math.radians(30)
SURF = [((A + 4.9393 * math.cos(_a), 4.9393 * math.sin(_a), 3.4393), "boss A fillet mid", 0.05),
        ((B + 4.9393 * math.cos(_a), 4.9393 * math.sin(_a), 3.4393), "boss B fillet mid", 0.05),
        ((A + 2.3 * math.cos(_a), 2.3 * math.sin(_a), 12.8), "chamfer mid", 0.05), ((A + 1.5, 0.3, 7.0), "pocket floor", 0.05),
        ((A + 4.0, 0, 13.0), "boss A top", 0.05), ((B + 0.6, 0.3, 5.0), "pilot B floor", 0.05), ((B + 3, 0, 13.0), "boss B top", 0.05),
        ((A + 2.1, 0, 10), "pocket wall", 0.05)]
COM_TOL = None
GENUS = 4
COMPONENTS = 1
_xbar = (5 / 6 - math.pi / 4) / (1 - math.pi / 4)  # centroid of the fillet spandrel, in units of R from the boss wall
ANALYTIC = (7200 - 4 * math.pi * 1.7 ** 2 * 3 + 2 * math.pi * 4.5 ** 2 * 10
            + 2 * (2 * math.pi * (4.5 + _xbar * 1.5) * (1 - math.pi / 4) * 1.5 ** 2)
            - math.pi * 2.1 ** 2 * 6 - (math.pi * 0.4 / 3 * (2.1 ** 2 + 2.1 * 2.5 + 2.5 ** 2) - math.pi * 2.1 ** 2 * 0.4)
            - math.pi * 1.25 ** 2 * 2 - math.pi * 1.25 ** 2 * 8)

if __name__ == "__main__":
    main(sys.modules[__name__])
