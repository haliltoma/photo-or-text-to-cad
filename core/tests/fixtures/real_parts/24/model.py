import math

from build123d import *

PARAMS = {"px": 70.0, "py": 40.0, "pt": 6.0, "m3_clear": 3.4, "m3_head": 6.7, "m4_clear": 4.5,
          "nut_af": 7.2, "nut_depth": 3.5, "m5_clear": 5.5, "slot_half": 4.0}
P = PARAMS
# csk depth (6.7-3.4)/2 = 1.65 ; expected volume ~16049.1, bbox -35..35, -20..20, 0..6
MIN3 = (Align.CENTER, Align.CENTER, Align.MIN)
t = P["pt"]
part = Box(P["px"], P["py"], t, align=MIN3)
r1, r2 = P["m3_clear"] / 2, P["m3_head"] / 2
csk_h = r2 - r1  # 90 deg included angle
for y in (-10, 10):
    part -= Pos(-25, y, -1) * Cylinder(r1, t + 2, align=MIN3)
    part -= Pos(-25, y, t - csk_h) * Cone(r1, r2, csk_h, align=MIN3)
# M4 clearance hole + hex nut pocket from the bottom (corners on the X axis)
part -= Pos(0, 0, -1) * Cylinder(P["m4_clear"] / 2, t + 2, align=MIN3)
circ_d = P["nut_af"] / math.cos(math.radians(30))  # corner to corner
hexa = Pos(0, 0, -1) * extrude(RegularPolygon(circ_d / 2, 6, major_radius=True), P["nut_depth"] + 1)
part -= hexa
# M5 oblong along Y
sl = Pos(25, 0, -1) * Box(P["m5_clear"], 2 * P["slot_half"], t + 2, align=MIN3)
for sy in (-1, 1):
    sl += Pos(25, sy * P["slot_half"], -1) * Cylinder(P["m5_clear"] / 2, t + 2, align=MIN3)
part -= sl
result = part
