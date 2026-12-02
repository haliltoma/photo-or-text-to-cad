import math, sys
from _expert import *

PART_ID, LEVEL = "25-chain-fillet-block", "expert"
P = dict(corner_r=6.0, top_r=2.0, slot_r=1.0, cham=1.0)
VARIANTS = {"top_fillet_r1": {"top_r": 1.0}, "slot_rim_r2": {"slot_r": 2.0}, "bottom_chamfer_0p5": {"cham": 0.5},
            "corner_r5": {"corner_r": 5.0}, "no_slot_rim_fillet": {"slot_r": 0.0}}
SUBTLE = ["top_fillet_r1", "slot_rim_r2", "bottom_chamfer_0p5", "corner_r5"]


def build(shift=0.0, drop=False, **over):
    q = {**P, **over}
    b = fillet(box(-30, 30, -20, 20, 0, 16).edges().filter_by(Axis.Z), q["corner_r"])
    top = [e for e in b.edges() if abs(e.center().Z - 16) < 1e-4]
    assert len(top) == 8
    b = fillet(top, q["top_r"])
    bot = [e for e in b.edges() if abs(e.center().Z) < 1e-4]
    assert len(bot) == 8
    b = chamfer(bot, q["cham"])
    if not drop:
        b -= cyl(4, 20, -7 + shift, 0, -2) + cyl(4, 20, 7 + shift, 0, -2) + box(-7 + shift, 7 + shift, -4, 4, -2, 18)
        if q["slot_r"] > 0:
            rim = [e for e in b.edges() if abs(e.center().Z - 16) < 1e-4 and abs(e.center().X - shift) < 12 and abs(e.center().Y) < 5]
            assert len(rim) == 4, len(rim)
            b = fillet(rim, q["slot_r"])
    return b


def pts():
    s = [((0, 12, 8), "block +y"), ((20, 0, 8), "block +x"), ((-20, 0, 8), "block -x"), ((25, -10, 8), "block corner side"),
         ((29.0, 0, 14.0), "inside top fillet +x"), ((-29.0, 5, 14.0), "inside top fillet -x"), ((0, 4.6, 8), "slot wall +y"),
         ((0, -4.6, 8), "slot wall -y"), ((11.6, 0, 8), "slot end wall +x"), ((-11.6, 0, 8), "slot end wall -x"),
         ((29.0, 0, 0.8), "under chamfer +x"), ((29.4, 5, 8), "outer wall"), ((0, 10, 1), "floor")]
    v = [((0, 0, 8), "slot centre"), ((7, 0, 8), "slot end centre +"), ((-7, 0, 8), "slot end centre -"), ((0, 2.5, 8), "slot +y"),
         ((0, 0, 18), "above"), ((0, 0, -2), "below"), ((29.8, 19.8, 8), "outside corner"), ((29.9, 0, 15.9), "sharp top corner +x"),
         ((-29.9, 0, 15.9), "sharp top corner -x"), ((29.9, 0, 0.1), "sharp bottom corner"), ((35, 0, 8), "beyond")]
    return s, v


SOLID, VOID = pts()
SECTIONS = [
    {"label": "YZ x=5.37 through slot", "origin": (5.37, 0, 0), "normal": (1, 0, 0), "u": (0, 1, 0), "perimeter": True,
     "tol_area": 0.12, "tol_perimeter": 0.15},
    {"label": "XZ y=10.37 solid side", "origin": (0, 10.37, 0), "normal": (0, -1, 0), "u": (1, 0, 0), "perimeter": True,
     "tol_area": 0.1, "tol_perimeter": 0.15},
    {"label": "XZ y=0.37 through slot", "origin": (0, 0.37, 0), "normal": (0, -1, 0), "u": (1, 0, 0), "perimeter": True,
     "tol_area": 0.15, "tol_perimeter": 0.2},
    {"label": "plan z=15.5", "origin": (0, 0, 15.5), "normal": (0, 0, 1), "perimeter": True, "tol_area": 1.2, "tol_perimeter": 1.0},
    {"label": "corner z=15.5", "origin": (0, 0, 15.5), "normal": (0, 0, 1), "u": (1, 0, 0), "window": [20, 10, 31, 21],
     "perimeter": True, "tol_area": 0.5, "tol_perimeter": 0.3},
]
_c = 24 + 4.8 / math.sqrt(2)
_d = 24 + 5.4 / math.sqrt(2)
RAYS = [
    {"label": "top fillet scan x=29.0", "origin": (29.0, 10.37, 30), "dir": (0, 0, -1), "tol": 0.05, "first_hit": True},
    {"label": "top fillet scan x=29.4", "origin": (29.4, 10.37, 30), "dir": (0, 0, -1), "tol": 0.05, "first_hit": True},
    {"label": "top fillet scan x=29.8", "origin": (29.8, 10.37, 30), "dir": (0, 0, -1), "tol": 0.05, "first_hit": True},
    {"label": "slot rim scan y=4.15", "origin": (2.3, 4.15, 30), "dir": (0, 0, -1), "tol": 0.04, "first_hit": True},
    {"label": "slot rim scan y=4.45", "origin": (2.3, 4.45, 30), "dir": (0, 0, -1), "tol": 0.04, "first_hit": True},
    {"label": "slot rim scan y=4.8", "origin": (2.3, 4.8, 30), "dir": (0, 0, -1), "tol": 0.04, "first_hit": True},
    {"label": "chamfer scan from below x=29.2", "origin": (29.2, 10.37, -10), "dir": (0, 0, 1), "tol": 0.05, "first_hit": True},
    {"label": "chamfer scan from below x=29.6", "origin": (29.6, 10.37, -10), "dir": (0, 0, 1), "tol": 0.05, "first_hit": True},
    {"label": "corner fillet scan r=4.8", "origin": (_c, _c - 10, 30), "dir": (0, 0, -1), "tol": 0.06, "first_hit": True},
    {"label": "corner fillet scan r=5.4", "origin": (_d, _d - 10, 30), "dir": (0, 0, -1), "tol": 0.06, "first_hit": True},
    {"label": "diagonal at z=8", "origin": (28.2426 + 20, 18.2426 + 20, 8), "dir": (-1, -1, 0), "tol": 0.08, "first_hit": True},
    {"label": "length at z=8", "origin": (-45, 10.37, 8), "dir": (1, 0, 0), "tol": 0.05, "first_hit": True},
]
SURF = [((29.4142, 10, 15.4142), "top fillet mid", 0.05), ((27.8284, 17.8284, 15.4142), "corner top fillet mid", 0.06),
        ((0, 4.2929, 15.7071), "slot rim fillet mid +y", 0.05), ((0, -4.2929, 15.7071), "slot rim fillet mid -y", 0.05),
        ((11.2929, 0, 15.7071), "slot end rim fillet mid", 0.06), ((29.5, 10, 0.5), "chamfer mid +x", 0.05),
        ((-29.5, -10, 0.5), "chamfer mid -x", 0.05), ((15, 5, 16), "top face", 0.05), ((10, 10, 0), "bottom face", 0.05),
        ((28.2426, 18.2426, 8), "vertical corner surface", 0.06)]
COM_TOL = 0.1
GENUS = 1
COMPONENTS = 1


def _analytic():
    A0 = 60 * 40 - (4 - math.pi) * 36
    P0 = 2 * (60 + 40) - 8 * 6 + 2 * math.pi * 6
    k = (5 / 6 - math.pi / 4) / (1 - math.pi / 4)
    top = (1 - math.pi / 4) * 4 * (P0 - 2 * math.pi * k * 2)
    cham = 0.5 * (P0 - 2 * math.pi / 3)
    slot_area = 14 * 8 + math.pi * 16
    ps = 2 * 14 + 2 * math.pi * 4
    rim = (1 - math.pi / 4) * 1 * (ps + 2 * math.pi * k * 1)
    return A0 * 16 - top - cham - slot_area * 16 - rim


ANALYTIC = _analytic()

if __name__ == "__main__":
    main(sys.modules[__name__])
