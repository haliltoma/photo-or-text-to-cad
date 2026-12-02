"""Model sources of the line-evaluation parts that exposed the delivery and visual-gate flaws.

They are self-contained versions of ``bench/reference/{11,14,20,23,28}-*.py`` (the reference
scripts import the bench helpers, which the sandbox cannot). Same geometry, same numbers.
"""

# 28: 36 spherical dimples in a thin tube. build123d meshes a sphere pole as a zero-area triangle;
# the pole sits exactly on the wall's outer surface here, so every dimple leaves one.
DIMPLED_SLEEVE = """
import math
from build123d import *

PARAMS = {"dimple_r": 2.5, "hole_d": 3.0, "stagger": 15.0}
RO, RI, H = 18.0, 14.0, 40.0
CCM = (Align.CENTER, Align.CENTER, Align.MIN)

p = Cylinder(RO, H, align=CCM) - Pos(0, 0, -1) * Cylinder(RI, H + 2, align=CCM)
for k, z in enumerate((10.0, 20.0, 30.0)):
    off = PARAMS["stagger"] if k % 2 == 1 else 0.0
    for j in range(12):
        a = math.radians(off + 30 * j)
        d = (math.cos(a), math.sin(a), 0.0)
        c = (d[0] * RO, d[1] * RO, z)
        p -= Solid.make_sphere(PARAMS["dimple_r"], Plane(origin=c, z_dir=d), -90, 90, 360)
for j in range(6):
    a = math.radians(60 * j)
    d = (math.cos(a), math.sin(a), 0.0)
    plane = Plane(origin=(d[0] * 10, d[1] * 10, 37.0), z_dir=d)
    p -= plane * Cylinder(PARAMS["hole_d"] / 2, 12, align=CCM)
result = p
"""

# 14: fluted knob. D bore from the bottom, twelve flutes, a dish on top.
FLUTED_KNOB = """
from build123d import *

PARAMS = {"r": 15.0, "h": 18.0}
CCM = (Align.CENTER, Align.CENTER, Align.MIN)
MMM = (Align.MIN, Align.MIN, Align.MIN)
p = Cylinder(PARAMS["r"], PARAMS["h"], align=CCM)
top = [e for e in p.edges() if abs(e.center().Z - PARAMS["h"]) < 1e-3]
p = fillet(top, 3)
for loc in PolarLocations(15, 12):
    p -= loc * Pos(0, 0, 9) * Cylinder(1.5, 24)
p -= (Pos(0, 0, -1) * Cylinder(4, 13, align=CCM)) & (Pos(-5, -5, -1) * Box(7.5, 10, 13, align=MMM))
p -= Pos(0, 0, 36.5) * Rot(90, 0, 0) * Sphere(20)
result = p
"""

# 11: pipe adapter. Counterbore from the bottom, a groove ring near the top.
PIPE_ADAPTER = """
from build123d import *

PARAMS = {"bore_d": 12.0}
CCM = (Align.CENTER, Align.CENTER, Align.MIN)


def cyl(r, h, z=0.0):
    return Pos(0, 0, z) * Cylinder(r, h, align=CCM)


p = cyl(14, 12) + Pos(0, 0, 12) * Cone(14, 9, 10, align=CCM) + cyl(9, 12.5, 21.5)
p -= cyl(PARAMS["bore_d"] / 2, 40, -3)
p -= cyl(9, 11, -3)
p -= cyl(10, 2, 28) - cyl(7.5, 2, 28)
result = p
"""

# 20: print-in-place pin. Two bodies: a block with a bore and two mount holes, and a pin that
# sits in the bore with a 0.4 mm axial gap (head and flange are wider than the bore).
PIN_IN_PLACE = """
from build123d import *

PARAMS = {"bore_d": 8.6, "pin_d": 8.0, "ax_gap": 0.4, "mount_d": 3.4}
CCM = (Align.CENTER, Align.CENTER, Align.MIN)
MMM = (Align.MIN, Align.MIN, Align.MIN)


def cyl(r, h, x=0.0, y=0.0, z=0.0):
    return Pos(x, y, z) * Cylinder(r, h, align=CCM)


g = PARAMS["ax_gap"]
blk = Pos(-20, -15, 0) * Box(40, 30, 10, align=MMM) - cyl(PARAMS["bore_d"] / 2, 12, 0, 0, -1)
for x in (15, -15):
    blk -= cyl(PARAMS["mount_d"] / 2, 12, x, 0, -1)
pin = cyl(PARAMS["pin_d"] / 2, 10 + 2 * g + 4, 0, 0, -g - 2)
pin += cyl(7, 2, 0, 0, 10 + g) + cyl(7, 2, 0, 0, -g - 2)
result = Compound([blk, pin])
"""

# 23: block with four compound-angle holes (none parallel to an axis). Hole 4 enters the -X face.
COMPOUND_ANGLE = """
import math
from build123d import *

PARAMS = {"t1": 22.0, "az2": 145.0, "d3": 5.0, "el4": -30.0}
CCM = (Align.CENTER, Align.CENTER, Align.MIN)


def tilt(theta, phi):
    t, f = math.radians(theta), math.radians(phi)
    return (math.sin(t) * math.cos(f), math.sin(t) * math.sin(f), -math.cos(t))


def drill(entry, d, r, length=120.0, back=12.0):
    n = math.sqrt(sum(c * c for c in d))
    d = tuple(c / n for c in d)
    start = tuple(e - c * back for e, c in zip(entry, d))
    return Plane(origin=start, z_dir=d) * Cylinder(r, length, align=CCM)


el, az = math.radians(PARAMS["el4"]), math.radians(15)
d4 = (math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el))
p = Pos(-25, -25, 0) * Box(50, 50, 30, align=(Align.MIN, Align.MIN, Align.MIN))
p -= drill((-16, -14, 30), tilt(PARAMS["t1"], 40), 2.5)
p -= drill((18, -16, 30), tilt(28, PARAMS["az2"]), 2.5)
p -= drill((-10, 15, 30), tilt(16, -80), PARAMS["d3"] / 2)
p -= drill((-25, -4, 24), d4, 2.5)
result = p
"""
