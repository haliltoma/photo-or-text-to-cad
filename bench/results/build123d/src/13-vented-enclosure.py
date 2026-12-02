from build123d import *
posts = [(24,14),(-24,14),(24,-14),(-24,-14)]
with BuildPart() as outer:
    with BuildSketch():
        RectangleRounded(70, 50, 5)
    extrude(amount=30)
    fillet(outer.faces().sort_by(Axis.Z)[0].edges(), 3)
with BuildPart() as inner:
    with BuildSketch(Plane.XY.offset(2)):
        RectangleRounded(66, 46, 3)
    extrude(amount=28)
    fillet(inner.faces().sort_by(Axis.Z)[0].edges(), 1)
with BuildPart() as p:
    add(outer.part)
    add(inner.part, mode=Mode.SUBTRACT)
    with BuildSketch(Plane.XY.offset(2)):
        with Locations(*posts):
            Circle(3.5)
    extrude(amount=12)
    with Locations(*[(x, y, 14) for x, y in posts]):
        Cylinder(1.4, 10, align=(Align.CENTER, Align.CENTER, Align.MAX), mode=Mode.SUBTRACT)
    with Locations(*[(x, 24, 15) for x in (-20,-12,-4,4,12,20)]):
        Box(2, 4, 12, mode=Mode.SUBTRACT)
export_stl(p.part, "../stl/13-vented-enclosure.stl", tolerance=0.01, angular_tolerance=0.1)
print(p.part.volume, p.part.bounding_box(), len(p.part.solids()))
