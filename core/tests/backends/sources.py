"""Parametric model sources used by the correctness tests (build123d, mm, Z up)."""

PLATE = """
from build123d import *
PARAMS = {"length": 60.0, "width": 40.0, "thick": 5.0, "hole_r": 3.0, "dx": 20.0, "dy": 10.0}
p = Box(PARAMS["length"], PARAMS["width"], PARAMS["thick"], align=(Align.CENTER, Align.CENTER, Align.MIN))
for sx in (-1, 1):
    for sy in (-1, 1):
        p -= Pos(sx * PARAMS["dx"], sy * PARAMS["dy"], 0) * Cylinder(PARAMS["hole_r"], 20)
result = p
"""

L_BRACKET = """
from build123d import *
PARAMS = {"base": 40.0, "height": 40.0, "depth": 30.0, "t": 3.0, "hole_r": 2.5}
MIN3 = (Align.MIN, Align.MIN, Align.MIN)
b, h, d, t = PARAMS["base"], PARAMS["height"], PARAMS["depth"], PARAMS["t"]
p = Box(b, d, t, align=MIN3) + Box(t, d, h, align=MIN3)
p -= Pos(25, 8, -1) * Cylinder(PARAMS["hole_r"], 5, align=(Align.CENTER, Align.CENTER, Align.MIN))
p -= Pos(-1, 15, 25) * Rot(0, 90, 0) * Cylinder(PARAMS["hole_r"], 5, align=(Align.CENTER, Align.CENTER, Align.MIN))
result = p
"""

SHELL = """
from build123d import *
PARAMS = {"w": 40.0, "d": 30.0, "h": 20.0, "wall": 2.0}
b = Box(PARAMS["w"], PARAMS["d"], PARAMS["h"], align=(Align.CENTER, Align.CENTER, Align.MIN))
top = b.faces().sort_by(Axis.Z)[-1]
result = offset(b, amount=-PARAMS["wall"], openings=top)
"""

TUBE_REVOLVE = """
from build123d import *
PARAMS = {"r_in": 10.0, "r_out": 15.0, "h": 8.0}
with BuildPart() as bp:
    with BuildSketch(Plane.XZ):
        with Locations(((PARAMS["r_in"] + PARAMS["r_out"]) / 2, PARAMS["h"] / 2)):
            Rectangle(PARAMS["r_out"] - PARAMS["r_in"], PARAMS["h"])
    revolve(axis=Axis.Z)
result = bp.part
"""

FILLET_BOX = """
from build123d import *
PARAMS = {"w": 30.0, "d": 20.0, "h": 10.0, "r": 3.0}
b = Box(PARAMS["w"], PARAMS["d"], PARAMS["h"], align=(Align.CENTER, Align.CENTER, Align.MIN))
result = fillet(b.edges().filter_by(Axis.Z), PARAMS["r"])
"""

BOSS_PLATE = """
from build123d import *
PARAMS = {"boss_r": 8.0, "boss_h": 12.0}
p = Box(50, 50, 5, align=(Align.CENTER, Align.CENTER, Align.MIN))
p += Pos(10, -5, 5) * Cylinder(PARAMS["boss_r"], PARAMS["boss_h"], align=(Align.CENTER, Align.CENTER, Align.MIN))
result = p
"""

SPHERE = """
from build123d import *
PARAMS = {"r": 12.0}
result = Sphere(PARAMS["r"])
"""

BORED_ROD = """
from build123d import *
PARAMS = {"r_out": 10.0, "r_bore": 6.0, "h": 30.0}
p = Cylinder(PARAMS["r_out"], PARAMS["h"], align=(Align.CENTER, Align.CENTER, Align.MIN))
p -= Cylinder(PARAMS["r_bore"], PARAMS["h"] * 2)
result = p
"""

CONE = """
from build123d import *
PARAMS = {"r1": 10.0, "r2": 3.0, "h": 20.0}
result = Cone(PARAMS["r1"], PARAMS["r2"], PARAMS["h"], align=(Align.CENTER, Align.CENTER, Align.MIN))
"""

# Valid B-rep whose default-tolerance STL is not watertight (reduced from bench part 14:
# the sphere's pole axis lies inside the cut region of the fluted knob).
OPEN_MESH_KNOB = """
from build123d import *
CCM = (Align.CENTER, Align.CENTER, Align.MIN)
p = Pos(0, 0, 0) * Cylinder(15, 18, align=CCM)
p = fillet([e for e in p.edges() if abs(e.center().Z - 18) < 1e-3], 3)
for loc in PolarLocations(15, 12):
    p -= loc * Pos(0, 0, 9) * Cylinder(1.5, 24)
dbore = (Pos(0, 0, -1) * Cylinder(4, 13, align=CCM)) & (Pos(-5, -5, -1) * Box(7.5, 10, 13, align=(Align.MIN,) * 3))
p -= dbore
p -= Pos(0, 0, 36.5) * Sphere(20)
result = p
"""

BRACKET_FLAT = """
from build123d import *
PARAMS = {"hole_r": 3.0}
MIN3 = (Align.MIN, Align.MIN, Align.MIN)
p = Box(60, 40, 4, align=MIN3) + Box(60, 4, 34 + 4, align=MIN3)
for x in (15, 45):
    p -= Pos(x, 22, -1) * Cylinder(PARAMS["hole_r"], 6, align=(Align.CENTER, Align.CENTER, Align.MIN))
result = p
"""

BOX = """
from build123d import *
result = Box(40, 30, 20)
"""

CYL_FILLET = """
from build123d import *
c = Cylinder(12, 30, align=(Align.CENTER, Align.CENTER, Align.MIN))
result = fillet(c.edges().filter_by_position(Axis.Z, 29, 31), 4)
"""
