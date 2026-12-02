from build123d import *

PARAMS = {"d_big": 28.0, "d_small": 18.0, "z_cone0": 12.0, "z_cone1": 22.0, "height": 34.0,
          "bore_d": 12.0, "socket_d": 18.0, "socket_depth": 8.0,
          "groove_z0": 28.0, "groove_z1": 30.0, "groove_d": 15.0}
P = PARAMS
# expected volume ~9531.07, bbox -14..14, -14..14, 0..34
Rb, Rs = P["d_big"] / 2, P["d_small"] / 2
with BuildSketch(Plane.XZ) as prof:
    with BuildLine():
        Polyline((0, 0), (Rb, 0), (Rb, P["z_cone0"]), (Rs, P["z_cone1"]), (Rs, P["height"]), (0, P["height"]), close=True)
    make_face()
part = revolve(prof.sketch, Axis.Z)
MIN3 = (Align.CENTER, Align.CENTER, Align.MIN)
part -= Pos(0, 0, -1) * Cylinder(P["bore_d"] / 2, P["height"] + 2, align=MIN3)
part -= Pos(0, 0, -1) * Cylinder(P["socket_d"] / 2, P["socket_depth"] + 1, align=MIN3)
ring = Pos(0, 0, P["groove_z0"]) * Cylinder(Rs + 1, P["groove_z1"] - P["groove_z0"], align=MIN3) \
    - Pos(0, 0, P["groove_z0"] - 1) * Cylinder(P["groove_d"] / 2, P["groove_z1"] - P["groove_z0"] + 2, align=MIN3)
part -= ring
result = part
