
from build123d import *

PARAMS = {"od": 36.0, "id": 28.0, "length": 40.0, "dimple_r": 2.5, "hole_d": 3.0, "hole_z": 37.0}
P = PARAMS
# expected: tube 16084.95 - 36 dimples*31.87 - 6 holes*28.31 = ~14767.7, bbox -18..18, -18..18, 0..40
R = P["od"] / 2
part = Cylinder(R, P["length"], align=(Align.CENTER, Align.CENTER, Align.MIN)) \
    - Cylinder(P["id"] / 2, P["length"] + 2, align=(Align.CENTER, Align.CENTER, Align.CENTER)).moved(Location((0, 0, P["length"] / 2)))
for z, off in ((10, 0), (20, 15), (30, 0)):
    for k in range(12):
        # oblique pole axis: poles/seams never coincide with the cylinder surface (tangential/vertical poles gave unstable booleans)
        ball = Solid.make_sphere(P["dimple_r"], Plane(origin=(0, 0, 0), z_dir=(0.31, 0.52, 0.79)), -90, 90, 360)
        part -= Rot(0, 0, off + 30 * k) * Pos(R, 0, z) * ball
for k in range(6):
    phi = 60 * k
    part -= Rot(0, 0, phi) * Pos(R - 2.5, 0, P["hole_z"]) * Rot(0, 90, 0) * Cylinder(P["hole_d"] / 2, 8)
result = part
