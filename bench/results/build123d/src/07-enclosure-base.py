from build123d import *
posts = [(22,12),(-22,12),(22,-12),(-22,-12)]
with BuildPart() as p:
    with BuildSketch():
        RectangleRounded(60, 40, 4)
    extrude(amount=25)
    with BuildSketch(Plane.XY.offset(2)):
        RectangleRounded(56, 36, 2)
    extrude(amount=23, mode=Mode.SUBTRACT)
    with BuildSketch(Plane.XY.offset(2)):
        with Locations(*posts):
            Circle(3)
    extrude(amount=10)
    with Locations(*[(x, y, 12) for x, y in posts]):
        Cylinder(1.25, 8, align=(Align.CENTER, Align.CENTER, Align.MAX), mode=Mode.SUBTRACT)
    with Locations((29, 0, 13)):
        Box(2.5, 12, 6, mode=Mode.SUBTRACT)
export_stl(p.part, "../stl/07-enclosure-base.stl", tolerance=0.01, angular_tolerance=0.1)
print(p.part.volume, p.part.bounding_box())
