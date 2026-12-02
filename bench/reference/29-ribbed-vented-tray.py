import math, sys
from _expert import *

PART_ID, LEVEL = "29-ribbed-vented-tray", "expert"
P = dict(wall=1.2, floor=1.6, slot_w=1.6, rib_top=12.0, pilot_d=2.5, bottom_r=1.5)
POSTS = [(31, 21), (-31, 21), (31, -21), (-31, -21)]
SLOT_X = [-15, -9, -3, 3, 9, 15]
RIB_X = [12, -12]
VARIANTS = {"vent_slot_w_2p0": {"slot_w": 2.0}, "rib_top_11": {"rib_top": 11.0}, "pilot_d_2p9": {"pilot_d": 2.9},
            "bottom_fillet_r0p5": {"bottom_r": 0.5}, "wall_1p5": {"wall": 1.5}}
SUBTLE = ["vent_slot_w_2p0", "rib_top_11", "pilot_d_2p9", "bottom_fillet_r0p5"]


def build(shift=0.0, drop=False, **over):
    q = {**P, **over}
    w, f = q["wall"], q["floor"]
    outer = fillet(box(-35, 35, -25, 25, 0, 22).edges().filter_by(Axis.Z), 4)
    bottom = [e for e in outer.edges() if abs(e.center().Z) < 1e-4]
    assert len(bottom) == 8
    outer = fillet(bottom, q["bottom_r"])
    cavity = fillet(box(-35 + w, 35 - w, -25 + w, 25 - w, f, 23).edges().filter_by(Axis.Z), 4 - w)
    p = outer - cavity
    if not drop:
        for x in RIB_X:
            p += box(x - 0.6, x + 0.6, -24.5, 24.5, f - 0.1, q["rib_top"])
    for i, (x, y) in enumerate(POSTS):
        p += cyl(3.5, 16 - (f - 0.1), x, y, f - 0.1)
    for i, (x, y) in enumerate(POSTS):
        p -= cyl(q["pilot_d"] / 2, 10.2, x, y - (shift if i == 0 else 0), 6)
    for x in SLOT_X:
        p -= box(x - q["slot_w"] / 2, x + q["slot_w"] / 2, -26, 26, 7, 19)
    return p


def pts():
    s = [((0, 0, 0.8), "floor"), ((0, 24.4, 12), "wall +y"), ((0, -24.4, 12), "wall -y"), ((34.4, 0, 12), "wall +x"), ((-34.4, 0, 12), "wall -x"),
         ((0, 24.4, 21.0), "wall top +y"), ((12, 0, 6), "rib 1"), ((-12, 10, 6), "rib 2"), ((12, -10, 10.5), "rib 1 high"),
         ((33.0, 21, 4), "post under pilot +x+y"), ((-28.6, 21, 10), "post body"), ((31, -23.4, 10), "post/wall")]
    v = [((0, 10, 12), "cavity"), ((6, 0, 6), "between ribs"), ((0, 0, 25), "above"), ((0, 0, -1), "below"), ((3, 24.4, 13), "slot +y"),
         ((-9, -24.4, 13), "slot -y"), ((9, 24.4, 8), "slot low +y"), ((40, 0, 10), "outside +x"), ((0, 30, 10), "outside +y"),
         ((12, 0, 13), "above rib"), ((34.9, 24.9, 10), "outside corner")]
    for i, (x, y) in enumerate(POSTS[:2]):
        a, b = small_hole_pts(x, y, 11, f"pilot {i}", 0.6, 1.85)
        s += a; v += b
    return s, v


def small_hole_pts(cx, cy, z, label, r_in, r_out):
    d = [(1, 0), (-1, 0), (0, 1), (0, -1)]
    return ([((cx + r_out * a, cy + r_out * b, z), f"{label} rim {k}") for k, (a, b) in enumerate(d)],
            [((cx, cy, z), f"{label} axis")] + [((cx + r_in * a, cy + r_in * b, z), f"{label} inner {k}") for k, (a, b) in enumerate(d)])


SOLID, VOID = pts()
SECTIONS = [
    {"label": "plan z=14.37", "origin": (0, 0, 14.37), "normal": (0, 0, 1), "perimeter": True, "tol_area": 2.0, "tol_perimeter": 2.0},
    {"label": "vent window z=13.13", "origin": (0, 0, 13.13), "normal": (0, 0, 1), "u": (1, 0, 0), "window": [-10, 22, 10, 26],
     "perimeter": True, "tol_area": 0.3, "tol_perimeter": 0.3},
    {"label": "rib z=6.13", "origin": (0, 0, 6.13), "normal": (0, 0, 1), "u": (1, 0, 0), "window": [8, -26, 16, 26],
     "perimeter": True, "tol_area": 0.3, "tol_perimeter": 0.3},
    {"label": "XZ y=0.37", "origin": (0, 0.37, 0), "normal": (0, -1, 0), "u": (1, 0, 0), "window": [-36, -1, 36, 23],
     "perimeter": True, "tol_area": 0.4, "tol_perimeter": 0.6},
    {"label": "corner post z=10.13", "origin": (0, 0, 10.13), "normal": (0, 0, 1), "u": (1, 0, 0), "window": [26, 16, 36, 26],
     "perimeter": True, "tol_area": 1.0, "tol_perimeter": 1.0},
]
RAYS = [
    {"label": "wall thickness along Y x=0.5", "origin": (0.5, -40, 12), "dir": (0, 1, 0), "tol": 0.05, "first_hit": True},
    {"label": "wall thickness along X y=0.37", "origin": (-45, 0.37, 6), "dir": (1, 0, 0), "tol": 0.05, "first_hit": True},
    {"label": "rib + floor down x=12", "origin": (12, 0.37, 30), "dir": (0, 0, -1), "tol": 0.05, "first_hit": True},
    {"label": "floor down", "origin": (0, 0.37, 30), "dir": (0, 0, -1), "tol": 0.05, "first_hit": True},
    {"label": "wall height", "origin": (0.5, 24.4, 40), "dir": (0, 0, -1), "tol": 0.05, "first_hit": True},
    {"label": "slot centre through both walls", "origin": (3, -40, 13), "dir": (0, 1, 0), "tol": 0.05},
]
for dx, kind in ((-0.65, "clear"), (0.65, "clear"), (-0.95, "solid"), (0.95, "solid")):
    RAYS.append({"label": f"slot width {kind} {dx}", "origin": (3 + dx, -40, 13), "dir": (0, 1, 0), "tol": 0.05, "first_hit": kind == "solid"})
for z, kind in ((7.15, "clear"), (18.85, "clear"), (6.85, "solid"), (19.15, "solid")):
    RAYS.append({"label": f"slot height {kind} {z}", "origin": (3, -40, z), "dir": (0, 1, 0), "tol": 0.05, "first_hit": kind == "solid"})
for y in (-24.0, -24.5, -24.8):
    RAYS.append({"label": f"bottom fillet scan y={y}", "origin": (0.5, y, -10), "dir": (0, 0, 1), "tol": 0.05, "first_hit": True})
RAYS += ring_rays((31, 21, 16), (0, 0, -1), 1.25, 0.06, "pilot 0", first=True)
SURF = [((0.5, -24.5607, 0.4393), "bottom fillet mid", 0.05), ((33.828, 23.828, 10), "outer corner arc", 0.06),
        ((32.98, 22.98, 19), "inner corner arc", 0.06), ((0.5, 24.4, 22), "wall top", 0.05), ((12, 5, 12), "rib top", 0.05),
        ((0, 5, 1.6), "floor top", 0.05), ((33.4, 21, 16), "post top", 0.05), ((31.5, 21, 6), "pilot floor", 0.05),
        ((3.8, 24.4, 13), "slot side", 0.05), ((3, 24.4, 19), "slot top", 0.05), ((3, 24.4, 7), "slot bottom", 0.05)]
COM_TOL = 0.15
GENUS = 12
COMPONENTS = 1
ANALYTIC = None

if __name__ == "__main__":
    main(sys.modules[__name__])
