from build123d import *
with BuildPart() as p:
    Cylinder(6, 10, align=(Align.CENTER, Align.CENTER, Align.MIN))
    chamfer(p.faces().sort_by(Axis.Z)[-1].edges(), 2)
    Hole(2.5)
export_stl(p.part, "../stl/03-spacer.stl", tolerance=0.01, angular_tolerance=0.1)
print(p.part.volume, p.part.bounding_box())
