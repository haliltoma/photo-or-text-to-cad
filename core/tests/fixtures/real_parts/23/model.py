import math

from build123d import *

PARAMS = {"bx": 50.0, "by": 50.0, "bz": 30.0, "hole_d": 5.0}
P = PARAMS
# volume ~72142.2 (block 75000 - holes 635.3+667.2+612.8+942.5), bbox -25..25, -25..25, 0..30
part = Box(P["bx"], P["by"], P["bz"], align=(Align.CENTER, Align.CENTER, Align.MIN))

def rad(a):
    return math.radians(a)

def top_dir(theta, phi):
    return (math.sin(rad(theta)) * math.cos(rad(phi)), math.sin(rad(theta)) * math.sin(rad(phi)), -math.cos(rad(theta)))

holes = [
    ((-16, -14, 30), top_dir(22, 40)),
    ((18, -16, 30), top_dir(28, 145)),
    ((-10, 15, 30), top_dir(16, -80)),
    ((-25, -4, 24), (math.cos(rad(30)) * math.cos(rad(15)), math.cos(rad(30)) * math.sin(rad(15)), -math.sin(rad(30)))),
]
for p, d in holes:
    cyl = Location(Plane(origin=p, z_dir=d)) * Cylinder(P["hole_d"] / 2, 150)
    part -= cyl
result = part
