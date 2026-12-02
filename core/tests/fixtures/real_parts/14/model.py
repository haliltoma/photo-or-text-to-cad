import math

from build123d import *

PARAMS = {"d_body": 30.0, "h_body": 18.0, "fillet_r": 3.0, "flute_d": 3.0, "flute_count": 12,
          "shaft_d": 8.0, "shaft_flat_x": 2.5, "shaft_depth": 12.0, "sphere_r": 20.0, "sphere_cz": 36.5}
P = PARAMS
R = P["d_body"] / 2
# expected volume ~11194, bbox -15..15, -15..15, 0..18
part = Cylinder(R, P["h_body"], align=(Align.CENTER, Align.CENTER, Align.MIN))
top_edges = part.edges().filter_by(GeomType.CIRCLE).filter_by_position(Axis.Z, P["h_body"] - 0.01, P["h_body"] + 0.01)
assert len(top_edges) == 1
part = fillet(top_edges, P["fillet_r"])
for k in range(int(P["flute_count"])):
    a = math.radians(360.0 / P["flute_count"] * k)
    part -= Pos(R * math.cos(a), R * math.sin(a), -1) * Cylinder(P["flute_d"] / 2, P["h_body"] + 2, align=(Align.CENTER, Align.CENTER, Align.MIN))
# D-shaft blind hole from the bottom
dcut = Pos(0, 0, -1) * Cylinder(P["shaft_d"] / 2, P["shaft_depth"] + 1, align=(Align.CENTER, Align.CENTER, Align.MIN))
dcut -= Pos(P["shaft_flat_x"] + 5, 0, -2) * Box(10, 20, P["shaft_depth"] + 4, align=(Align.CENTER, Align.CENTER, Align.MIN))
part -= dcut
# spherical dimple on top
ball = Solid.make_sphere(P["sphere_r"], Plane.YZ, -90, 90, 360)
part -= Pos(0, 0, P["sphere_cz"]) * ball
result = part
