from build123d import *
with BuildPart() as p:
    Box(40, 30, 12, align=(Align.CENTER, Align.CENTER, Align.MIN))
    with BuildSketch(Plane.XY.offset(4)) as s:
        Rectangle(24, 14)
        fillet(s.vertices(), 2)
    extrude(amount=8, mode=Mode.SUBTRACT)
    with Locations((16.5,9),(-16.5,9),(16.5,-9),(-16.5,-9)):
        Hole(2)
export_stl(p.part, "../stl/05-pocket-block.stl", tolerance=0.01, angular_tolerance=0.1)
print(p.part.volume, p.part.bounding_box())
