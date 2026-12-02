from build123d import *

PARAMS = {
    "plate_x": 60.0,
    "plate_y": 40.0,
    "plate_t": 2.0,
    "plate_r": 4.0,
    "lip_h": 3.0,
    "lip_out_x": 55.6,
    "lip_out_y": 35.6,
    "lip_out_r": 1.8,
    "lip_in_x": 53.2,
    "lip_in_y": 33.2,
    "lip_in_r": 0.6,
    "screw_d": 3.2,
    "screw_x": 22.0,
    "screw_y": 12.0,
    "vent_len": 20.0,
    "vent_w": 2.0,
    "vent_pitch": 6.0,
}
P = PARAMS
MIN_Z = (Align.CENTER, Align.CENTER, Align.MIN)


def rbox(x, y, h, r):
    b = Box(x, y, h, align=MIN_Z)
    return fillet(b.edges().filter_by(Axis.Z), r)


t, lh = P["plate_t"], P["lip_h"]
plate = rbox(P["plate_x"], P["plate_y"], t, P["plate_r"])
lip = rbox(P["lip_out_x"], P["lip_out_y"], lh, P["lip_out_r"]) - rbox(
    P["lip_in_x"], P["lip_in_y"], lh, P["lip_in_r"]
)
part = plate + Pos(0, 0, t) * lip
for sx in (1, -1):
    for sy in (1, -1):
        part -= Pos(sx * P["screw_x"], sy * P["screw_y"], t / 2) * Cylinder(P["screw_d"] / 2, t + 2)
for k in (-1, 0, 1):
    part -= Pos(0, k * P["vent_pitch"], t / 2) * Box(P["vent_len"], P["vent_w"], t + 2)
result = part
