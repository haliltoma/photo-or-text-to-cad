from build123d import *
with BuildPart() as p:
    Box(80, 50, 4, align=(Align.CENTER, Align.CENTER, Align.MIN))
    fillet(p.edges().filter_by(Axis.Z), 5)
    with Locations((32,17),(-32,17),(32,-17),(-32,-17)):
        Hole(2.5)
export_stl(p.part, "../stl/01-mounting-plate.stl", tolerance=0.01, angular_tolerance=0.1)
print(p.part.volume, p.part.bounding_box())
