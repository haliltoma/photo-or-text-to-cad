from build123d import *

PARAMS = {"hole_x": 15.0, "base_hole_y": 28.0, "flange_hole_z": 22.0, "w": 60.0, "d": 40.0, "h": 34.0, "t": 4.0, "hole_d": 4.5}
P = PARAMS
MIN3 = (Align.MIN, Align.MIN, Align.MIN)
# base X 0..60, Y 0..40, Z 0..4 ; flange X 0..60, Y 0..4, Z 0..34
part = Box(P["w"], P["d"], P["t"], align=MIN3) + Box(P["w"], P["t"], P["h"], align=MIN3)
ZC = (Align.CENTER, Align.CENTER, Align.MIN)
for x in (P["hole_x"], P["w"] - P["hole_x"]):
    part -= Pos(x, P["base_hole_y"], -1) * Cylinder(P["hole_d"] / 2, P["t"] + 2, align=ZC)
    # flange hole along +Y
    part -= Pos(x, -1, P["flange_hole_z"]) * Rot(-90, 0, 0) * Cylinder(P["hole_d"] / 2, P["t"] + 2, align=ZC)
result = part
