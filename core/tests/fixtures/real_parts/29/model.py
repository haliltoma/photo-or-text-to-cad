from build123d import *

PARAMS = {"wall": 1.2, "floor_t": 1.6, "post_d": 7.0}
P = dict(
    PARAMS,
    x=70.0,
    y=50.0,
    h=22.0,
    r_out=4.0,
    r_bottom=1.5,
    rib_top=12.0,
    post_top=16.0,
    post_hole_d=2.5,
    post_hole_depth=10.0,
    vent_w=1.6,
    vent_z0=7.0,
    vent_z1=19.0,
)
CZ = (Align.CENTER, Align.CENTER, Align.MIN)
W, FT, H = P["wall"], P["floor_t"], P["h"]
ix, iy = P["x"] / 2 - W, P["y"] / 2 - W  # 33.8, 23.8
r_in = P["r_out"] - W  # 2.8

# outer shell: rounded rectangle prism, bottom edges filleted
outer = extrude(RectangleRounded(P["x"], P["y"], P["r_out"]), H)
bottom_edges = outer.edges().filter_by_position(Axis.Z, -0.01, 0.01)
assert len(bottom_edges) == 8, len(bottom_edges)
outer = fillet(bottom_edges, P["r_bottom"])
# cavity from the floor to the open top
cavity = Pos(0, 0, FT) * extrude(RectangleRounded(2 * ix, 2 * iy, r_in), H - FT + 1)
body = outer - cavity
# ribs (along Y, wall to wall)
for xc in (12.0, -12.0):
    body += Pos(xc, 0, FT) * Box(W, 2 * iy, P["rib_top"] - FT, align=CZ)
# screw posts with blind holes
for sx in (1, -1):
    for sy in (1, -1):
        px, py = sx * (ix - r_in), sy * (iy - r_in)  # 31, 21
        body += Pos(px, py, FT) * Cylinder(P["post_d"] / 2, P["post_top"] - FT, align=CZ)
        body -= Pos(px, py, P["post_top"] - P["post_hole_depth"]) * Cylinder(
            P["post_hole_d"] / 2, P["post_hole_depth"] + 1, align=CZ
        )
# vent slots through both long walls
for xc in (-15, -9, -3, 3, 9, 15):
    for sy in (1, -1):
        body -= Pos(xc, sy * (iy + W / 2 + 0.0), P["vent_z0"]) * Box(
            P["vent_w"], W + 2.0, P["vent_z1"] - P["vent_z0"], align=CZ
        )
assert len(body.solids()) == 1
result = body
