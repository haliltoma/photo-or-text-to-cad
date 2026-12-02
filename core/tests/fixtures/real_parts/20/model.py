from build123d import *

PARAMS = {"block_x": 40.0, "block_y": 30.0, "block_z": 10.0, "hole_d": 8.6, "mount_d": 3.4, "mount_x": 15.0,
          "shaft_d": 8.0, "head_d": 14.0, "pin_z0": -2.4, "pin_z1": 12.4, "cap_t": 2.0}
P = PARAMS
# block 11237.54 mm3, pin 1158.62 mm3, total 12396.15; radial gap 0.3, axial gaps 0.4
MIN3 = (Align.CENTER, Align.CENTER, Align.MIN)
block = Box(P["block_x"], P["block_y"], P["block_z"], align=MIN3)
block -= Pos(0, 0, -1) * Cylinder(P["hole_d"] / 2, P["block_z"] + 2, align=MIN3)
for sx in (-1, 1):
    block -= Pos(sx * P["mount_x"], 0, -1) * Cylinder(P["mount_d"] / 2, P["block_z"] + 2, align=MIN3)
h = P["pin_z1"] - P["pin_z0"]
pin = Pos(0, 0, P["pin_z0"]) * Cylinder(P["shaft_d"] / 2, h, align=MIN3)
pin += Pos(0, 0, P["pin_z0"]) * Cylinder(P["head_d"] / 2, P["cap_t"], align=MIN3)
pin += Pos(0, 0, P["pin_z1"] - P["cap_t"]) * Cylinder(P["head_d"] / 2, P["cap_t"], align=MIN3)
result = Compound([block, pin])
