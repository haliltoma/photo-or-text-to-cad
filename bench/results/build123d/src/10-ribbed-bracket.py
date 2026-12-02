from build123d import *
with BuildPart() as p:
    with Locations((0,0,2)):
        Box(60, 40, 4)
    with Locations((0,-18,20)):
        Box(60, 4, 40)
    for x in (15, -15):
        with BuildSketch(Plane.YZ.offset(x - 1.5)):
            Polygon((-16,4),(14,4),(-16,34), align=None)
        extrude(amount=3)
    with Locations((22,8,4),(-22,8,4)):
        Cylinder(2.5, 4, align=(Align.CENTER,Align.CENTER,Align.MAX), mode=Mode.SUBTRACT)
    with Locations((22,-18,28),(-22,-18,28)):
        Cylinder(2.5, 6, rotation=(90,0,0), mode=Mode.SUBTRACT)
export_stl(p.part, "../stl/10-ribbed-bracket.stl", tolerance=0.01, angular_tolerance=0.1)
print(p.part.volume, p.part.bounding_box())
