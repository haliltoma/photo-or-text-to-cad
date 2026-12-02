from build123d import *
holes = [(22,12),(-22,12),(22,-12),(-22,-12)]
with BuildPart() as p:
    with BuildSketch():
        RectangleRounded(60, 40, 4)
    extrude(amount=2)
    with BuildSketch(Plane.XY.offset(2)):
        RectangleRounded(55.6, 35.6, 1.8)
        RectangleRounded(53.2, 33.2, 0.6, mode=Mode.SUBTRACT)
    extrude(amount=3)
    with BuildSketch():
        with Locations(*holes):
            Circle(1.6)
        with Locations((0,-6),(0,0),(0,6)):
            Rectangle(20, 2)
    extrude(amount=2, mode=Mode.SUBTRACT)
export_stl(p.part, "../stl/08-enclosure-lid.stl", tolerance=0.01, angular_tolerance=0.1)
print(p.part.volume, p.part.bounding_box())
