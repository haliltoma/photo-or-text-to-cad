from build123d import *

PARAMS = {
    "len_x": 70.0,
    "len_y": 50.0,
    "height": 30.0,
    "wall": 2.0,
    "outer_r": 5.0,
    "bottom_r": 3.0,
    "inner_r": 3.0,
    "inner_floor_r": 1.0,
    "post_d": 7.0,
    "post_top": 14.0,
    "post_x": 24.0,
    "post_y": 14.0,
    "hole_d": 2.8,
    "hole_depth": 10.0,
    "vent_w": 2.0,
    "vent_z0": 9.0,
    "vent_z1": 21.0,
    "vent_pitch": 8.0,
}
P = PARAMS
# expected volume ~20485 mm3; bbox X +-35, Y +-25, Z 0..30
MINZ = (Align.CENTER, Align.CENTER, Align.MIN)


def rounded_box(lx, ly, h, r_vert, r_bottom):
    b = Box(lx, ly, h, align=MINZ)
    b = fillet(b.edges().filter_by(Axis.Z), r_vert)
    bottom = [e for e in b.edges() if abs(e.center().Z) < 1e-6]
    assert len(bottom) == 8, len(bottom)
    return fillet(bottom, r_bottom)


body = rounded_box(P["len_x"], P["len_y"], P["height"], P["outer_r"], P["bottom_r"])
cav = rounded_box(
    P["len_x"] - 2 * P["wall"],
    P["len_y"] - 2 * P["wall"],
    P["height"],
    P["inner_r"],
    P["inner_floor_r"],
)
body -= Pos(0, 0, P["wall"]) * cav  # cavity Z 2..32, open top
for sx in (1, -1):
    for sy in (1, -1):
        x, y = sx * P["post_x"], sy * P["post_y"]
        body += Pos(x, y, P["wall"]) * Cylinder(
            P["post_d"] / 2, P["post_top"] - P["wall"], align=MINZ
        )
        body -= Pos(x, y, P["post_top"] - P["hole_depth"]) * Cylinder(
            P["hole_d"] / 2, P["hole_depth"] + 1, align=MINZ
        )
zc = (P["vent_z0"] + P["vent_z1"]) / 2
for i in range(6):
    xc = (i - 2.5) * P["vent_pitch"]
    # slot through +Y wall only (Y 23..25); box spans Y 22.5..26 so it cannot touch the -Y wall
    body -= Pos(xc, P["len_y"] / 2 - P["wall"] / 2, zc) * Box(
        P["vent_w"], P["wall"] + 1.0, P["vent_z1"] - P["vent_z0"]
    )
result = body
