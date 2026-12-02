import math, sys
from _expert import *

PART_ID, LEVEL = "28-dimpled-sleeve", "expert"
P = dict(dimple_r=2.5, hole_d=3.0, stagger=15.0, rows=(10.0, 20.0, 30.0))
RO, RI, H = 18.0, 14.0, 40.0
HOLE_Z = 37.0
VARIANTS = {"dimple_r_2p65": {"dimple_r": 2.65}, "radial_hole_d_3p4": {"hole_d": 3.4}, "no_stagger": {"stagger": 0.0},
            "row_pitch_9": {"rows": (10.0, 19.0, 28.0)}}
SUBTLE = ["dimple_r_2p65", "radial_hole_d_3p4"]
# 36 sphere pockets in a thin tube: the 0.002/0.05 default gives ~540k triangles, which no modeller mesh has
TESS = {"fine": (0.01, 0.1)}
CROSS_REL = 0.002


def radial(deg):
    a = math.radians(deg)
    return np.array([math.cos(a), math.sin(a), 0.0])


def build(shift=0.0, drop=False, **over):
    q = {**P, **over}
    p = cyl(RO, H, 0, 0, 0) - cyl(RI, H + 2, 0, 0, -1)
    for k, z in enumerate(q["rows"]):
        off = q["stagger"] if k % 2 == 1 else 0.0
        for j in range(12):
            d = radial(off + 30 * j)
            c = d * RO + np.array([0, 0, z])
            # sphere poles on the tangent: they stay outside the pipe wall (a pole inside the cut region leaves the mesh open)
            p -= Solid.make_sphere(q["dimple_r"], Plane(origin=tuple(c), z_dir=(-d[1], d[0], 0.0)), -90, 90, 360)
    if not drop:
        for j in range(6):
            d = radial(60 * j)
            z = HOLE_Z + (shift if j == 0 else 0)
            p -= cyl_dir(np.array([0, 0, z]) + d * 10, d, q["hole_d"] / 2, 12)
    return p


def pts():
    s = [((16, 0, 2), "wall low +x"), ((0, 16, 2), "wall low +y"), ((-16, 0, 15), "wall between rows"), ((0, -16, 25), "wall between rows 2"),
         ((15.0, 0, 10), "under dimple floor"), ((16, 0, 20), "no dimple at 0 deg row 2"), ((-16, 0, 20), "no dimple at 180 deg row 2"),
         ((16 * math.cos(math.radians(45)), 16 * math.sin(math.radians(45)), 10), "no dimple at 45 deg row 1"),
         ((0, -16, 38.5), "wall below top"), ((0, 16, 34), "wall under holes")]
    v = [((17.0, 0, 10), "dimple row1 0deg"), ((-17.0, 0, 10), "dimple row1 180deg"), ((16.5, 0, 30), "dimple row3 0deg"),
         ((17.0 * math.cos(math.radians(15)), 17.0 * math.sin(math.radians(15)), 20), "dimple row2 15deg"),
         ((0, 0, 20), "bore"), ((8, 0, 20), "bore 2"), ((0, 0, 45), "above"), ((25, 0, 20), "outside"), ((0, 25, 5), "outside 2"), ((0, 0, -3), "below")]
    for j in (0, 1, 3):
        d = radial(60 * j)
        a, b = circle_pts(np.array([0, 0, HOLE_Z]) + d * 10, d, 1.5, [6.0], f"radial hole {j}")
        s += a; v += b
    return s, v


SOLID, VOID = pts()
_u15 = (math.cos(math.radians(15)), math.sin(math.radians(15)), 0)
SECTIONS = [
    {"label": "dimple 0deg row1 z=10.2", "origin": (0, 0, 10.2), "normal": (0, 0, 1), "u": (1, 0, 0), "window": [14, -5, 20, 5],
     "perimeter": True, "tol_area": 1.0, "tol_perimeter": 0.8},
    {"label": "dimple 15deg row2 z=20.2", "origin": (0, 0, 20.2), "normal": (0, 0, 1), "u": _u15, "window": [14, -5, 20, 5],
     "perimeter": True, "tol_area": 1.0, "tol_perimeter": 0.8},
    {"label": "no dimple 0deg row2 z=20.2", "origin": (0, 0, 20.2), "normal": (0, 0, 1), "u": (1, 0, 0), "window": [14, -5, 20, 5],
     "perimeter": True, "tol_area": 1.0, "tol_perimeter": 0.8},
    {"label": "radial hole z=37.2", "origin": (0, 0, 37.2), "normal": (0, 0, 1), "u": (1, 0, 0), "window": [13, -4, 19, 4],
     "perimeter": True, "tol_area": 0.8, "tol_perimeter": 0.8},
]
RAYS = [
    {"label": "dimple 0deg row1", "origin": (30, 0, 10), "dir": (-1, 0, 0), "tol": 0.1, "first_hit": True},
    {"label": "dimple 15deg row2", "origin": (30 * math.cos(math.radians(15)), 30 * math.sin(math.radians(15)), 20),
     "dir": (-math.cos(math.radians(15)), -math.sin(math.radians(15)), 0), "tol": 0.1, "first_hit": True},
    {"label": "no dimple 0deg row2", "origin": (30, 0, 20), "dir": (-1, 0, 0), "tol": 0.1, "first_hit": True},
    {"label": "dimple 0deg row3", "origin": (30, 0, 30), "dir": (-1, 0, 0), "tol": 0.1, "first_hit": True},
    {"label": "dimple 45deg row3? none", "origin": (30 * math.cos(math.radians(45)), 30 * math.sin(math.radians(45)), 30),
     "dir": (-math.cos(math.radians(45)), -math.sin(math.radians(45)), 0), "tol": 0.1, "first_hit": True},
]
for j in (0, 1):
    d = radial(60 * j)
    RAYS += ring_rays(np.array([0, 0, HOLE_Z]) + d * 18, -d, 1.5, 0.07, f"radial hole {j}", first=True)
SURF = []
for lab, deg, z in (("row1 0deg", 0, 10.0), ("row2 15deg", 15, 20.0), ("row3 0deg", 0, 30.0)):
    d = radial(deg)
    C = d * RO + np.array([0, 0, z])
    side = np.array([-d[1], d[0], 0.0])
    up = np.array([0, 0, 1.0])
    for name, vec in (("floor", -d), ("up", -0.6 * d + 0.8 * up), ("down", -0.6 * d - 0.8 * up), ("side+", -0.6 * d + 0.8 * side), ("side-", -0.6 * d - 0.8 * side)):
        SURF.append((tuple(C + 2.5 * vec), f"dimple {lab} {name}", 0.06))
SURF += [((16, 0, 40), "top face", 0.05), ((16, 0, 0), "bottom face", 0.05)]
COM_TOL = 0.1
GENUS = 7
COMPONENTS = 1
ANALYTIC = None

if __name__ == "__main__":
    main(sys.modules[__name__])
