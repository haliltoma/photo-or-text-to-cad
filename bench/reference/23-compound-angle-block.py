import math, sys
from _expert import *

PART_ID, LEVEL = "23-compound-angle-block", "expert"
P = dict(t1=22.0, az2=145.0, d3=5.0, el4=-30.0)
R = 2.5


def holes(q):
    """(entry point, unit axis direction, radius, entry-plane normal)"""
    el = math.radians(q["el4"]); az = math.radians(15)
    d4 = np.array([math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)])
    return [((-16, -14, 30), tilt_dir(q["t1"], 40), R, (0, 0, 1)),
            ((18, -16, 30), tilt_dir(28, q["az2"]), R, (0, 0, 1)),
            ((-10, 15, 30), tilt_dir(16, -80), q["d3"] / 2, (0, 0, 1)),
            ((-25, -4, 24), d4, R, (1, 0, 0))]


VARIANTS = {"hole1_tilt_22p8": {"t1": 22.8}, "hole3_dia_5p4": {"d3": 5.4}, "hole2_azimuth_146p5": {"az2": 146.5},
            "hole4_elev_29p4": {"el4": -29.4}, "hole1_wrong_way": {"t1": -22.0}}
SUBTLE = ["hole1_tilt_22p8", "hole3_dia_5p4", "hole2_azimuth_146p5", "hole4_elev_29p4"]


def build(shift=0.0, drop=False, **over):
    q = {**P, **over}
    p = box(-25, 25, -25, 25, 0, 30)
    for i, (e, d, r, n) in enumerate(holes(q)):
        if drop and i == 2:
            continue
        e = np.array(e, float) + (np.array([shift, 0, 0]) if i == 0 else 0)
        p -= cyl_dir(e, d, r, 120, back=12)
    return p


def pts():
    s, v = [], []
    for i, (e, d, r, n) in enumerate(holes(P)):
        depths = [5, 16, 27] if i < 3 else [8, 22, 36]
        a, b = circle_pts(e, d, r, depths, f"hole {i}")
        s += a; v += b
    s += [((20, 20, 15), "block +x+y"), ((0, -22, 20), "block -y"), ((22, -5, 5), "block +x low"), ((-22, 20, 25), "block -x+y high")]
    v += [((0, 0, 35), "above"), ((0, 0, -3), "below"), ((30, 0, 15), "beyond +x")]
    return s, v


SOLID, VOID = pts()
SECTIONS = []
for i, (e, d, r, n) in enumerate(holes(P)):
    s_depth = 14.0 if i < 3 else 24.0
    c = np.array(e, float) + d * s_depth
    ref = np.array([0.0, 0.0, 1.0])
    ee = unit(np.cross(d, ref))
    SECTIONS.append({"label": f"hole {i} cross-section", "origin": tuple(c), "normal": tuple(d), "u": tuple(ee),
                     "window": [-3.2, -3.2, 3.2, 3.2], "perimeter": True, "tol_area": 0.4, "tol_perimeter": 0.25})
SECTIONS.append({"label": "plan z=15.13", "origin": (0, 0, 15.13), "normal": (0, 0, 1), "perimeter": True,
                 "tol_area": 3.0, "tol_perimeter": 2.0})
RAYS = []
for i, (e, d, r, n) in enumerate(holes(P)):
    RAYS += ring_rays(e, d, r, 0.07, f"hole {i}", first=True)
SURF = []
for i, (e, d, r, n) in enumerate(holes(P)):
    for k, p in enumerate(entry_ellipse_pts(e, d, n, r)):
        SURF.append((tuple(p), f"hole {i} entry ellipse {k}", 0.06))
COM_TOL = None
GENUS = 4
COMPONENTS = 1


def _analytic():
    v = 50 * 50 * 30.0
    for e, d, r, n in holes(P):
        e = np.array(e, float)
        # axis length between its crossings of the entry plane and the bottom plane z=0
        t_bottom = -e[2] / d[2]
        v -= math.pi * r * r * t_bottom
    return v


ANALYTIC = _analytic()

if __name__ == "__main__":
    main(sys.modules[__name__])
