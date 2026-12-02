import math, sys
from _expert import *

PART_ID, LEVEL = "26-compression-spring", "expert"
P = dict(R=7.0, pitch=5.0, r=0.9, turns=5, hand=1)
VARIANTS = {"pitch_5p05": {"pitch": 5.05}, "mean_radius_7p1": {"R": 7.1}, "left_handed": {"hand": -1},
            "wire_d_2p0": {"r": 1.0}, "four_turns": {"turns": 4}}
SUBTLE = ["pitch_5p05", "mean_radius_7p1"]
# a 221 mm long 1.8 mm wire needs a lighter mesh than the 0.002 mm default (which gives ~700k triangles)
TESS = {"fine": (0.006, 0.1), "ultra": (0.006, 0.1)}
CROSS_REL = 0.012


def build(shift=0.0, drop=False, **over):
    q = {**P, **over}
    R, p, r, hand = q["R"], q["pitch"], q["r"], q["hand"]
    turns = 4 if drop else q["turns"]
    path = Helix(pitch=p, height=p * turns, radius=R, lefthand=(hand < 0))
    plane = Plane(origin=(R, 0, 0), z_dir=Vector(0, hand * R, p / (2 * math.pi)))
    s = Solid.sweep(Face(Wire.make_circle(r, plane)), path, is_frenet=True)
    return Pos(shift, 0, 0) * s


def centre(t, R=7.0, p=5.0):
    return np.array([R * math.cos(t), R * math.sin(t), p * t / (2 * math.pi)])


def pts():
    s = [(tuple(centre(t)), f"wire centre t={t / math.pi:.1f}pi") for t in (0.5 * math.pi, math.pi, 1.5 * math.pi, 2 * math.pi, 3 * math.pi, 4 * math.pi, 5 * math.pi, 6 * math.pi, 7.5 * math.pi, 8 * math.pi, 9.5 * math.pi)]
    v = [((0, 0, 10), "axis mid"), ((0, 0, 0), "axis bottom"), ((0, 0, 25), "axis top"), ((7, 0, 2.5), "gap right"), ((7, 0, 7.5), "gap right 2"),
         ((-7, 0, 5.0), "gap left"), ((-7, 0, 15.0), "gap left 2"), ((10, 0, 10), "outside"), ((3, 0, 12.5), "inside"), ((7, 0, 30), "above"),
         ((0, 0, -3), "below"), ((0, 7, 8.75), "gap +y")]
    return s, v


SOLID, VOID = pts()
_al = math.radians(40)
_n = (-math.sin(_al), math.cos(_al), 0)
_z_right = 5 * _al / (2 * math.pi)
_z_left = 5 * (_al + math.pi) / (2 * math.pi)
SECTIONS = [
    {"label": "meridian cut, all coils right", "origin": (0, 0, 0), "normal": _n, "u": (0, 0, 1), "window": [-2, 5.5, 28, 8.5],
     "perimeter": True, "tol_area": 0.5, "tol_perimeter": 0.5},
    {"label": "meridian cut, all coils left", "origin": (0, 0, 0), "normal": _n, "u": (0, 0, 1), "window": [-2, -8.5, 28, -5.5],
     "perimeter": True, "tol_area": 0.5, "tol_perimeter": 0.5},
    {"label": "meridian cut, coil right k=2", "origin": (0, 0, 0), "normal": _n, "u": (0, 0, 1),
     "window": [_z_right + 10 - 1.15, 5.5, _z_right + 10 + 1.15, 8.5], "perimeter": True, "tol_area": 0.12, "tol_perimeter": 0.12},
    {"label": "meridian cut, coil left k=1", "origin": (0, 0, 0), "normal": _n, "u": (0, 0, 1),
     "window": [_z_left + 5 - 1.15, -8.5, _z_left + 5 + 1.15, -5.5], "perimeter": True, "tol_area": 0.12, "tol_perimeter": 0.12},
]
_cx, _cy = 7 * math.cos(_al), 7 * math.sin(_al)
RAYS = [
    {"label": "across left coil z=2.5", "origin": (-30, 0, 2.5), "dir": (1, 0, 0), "tol": 0.06, "first_hit": True},
    {"label": "across left coil z=3.0", "origin": (-30, 0, 3.0), "dir": (1, 0, 0), "tol": 0.06, "first_hit": True},
    {"label": "across left coil z=7.5", "origin": (-30, 0, 7.5), "dir": (1, 0, 0), "tol": 0.06, "first_hit": True},
    {"label": "across right coil z=10", "origin": (-30, 0, 10.0), "dir": (1, 0, 0), "tol": 0.06, "first_hit": True},
    {"label": "down the left side x=-7", "origin": (-7, 0, 40), "dir": (0, 0, -1), "tol": 0.06, "first_hit": True},
    {"label": "down the 40deg line", "origin": (_cx, _cy, 40), "dir": (0, 0, -1), "tol": 0.06, "first_hit": True},
    {"label": "down the 220deg line", "origin": (-_cx, -_cy, 40), "dir": (0, 0, -1), "tol": 0.06, "first_hit": True},
]
SURF = []
for t in (math.pi, 5 * math.pi, 1.5 * math.pi + 4 * math.pi):
    c = centre(t)
    rad = np.array([math.cos(t), math.sin(t), 0.0])
    tan = np.array([-7 * math.sin(t), 7 * math.cos(t), 5 / (2 * math.pi)])
    w = unit(np.cross(tan, rad))
    SURF += [(tuple(c + 0.9 * rad), f"outer equator t={t / math.pi:.1f}pi", 0.04), (tuple(c - 0.9 * rad), f"inner equator t={t / math.pi:.1f}pi", 0.04),
             (tuple(c + 0.9 * w), f"wire side t={t / math.pi:.1f}pi", 0.04)]
COM_TOL = 0.15
GENUS = 0
COMPONENTS = 1
ANALYTIC = math.pi * 0.9 ** 2 * 5 * math.sqrt((2 * math.pi * 7) ** 2 + 5 ** 2)

if __name__ == "__main__":
    main(sys.modules[__name__])
