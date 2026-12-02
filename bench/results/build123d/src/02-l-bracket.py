from build123d import *
with BuildPart() as p:
    with Locations((20,0,1.5)):
        Box(40, 30, 3)
    with Locations((1.5,0,20)):
        Box(3, 30, 40)
    with Locations((25,8,3),(25,-8,3)):
        Hole(2.5, depth=3)
    # wall holes along X
    with BuildPart(mode=Mode.SUBTRACT):
        for y in (8,-8):
            with Locations(Plane.YZ.offset(0)*Pos(y,25,0)):
                Cylinder(2.5, 10, align=(Align.CENTER,Align.CENTER,Align.MIN))
export_stl(p.part, "../stl/02-l-bracket.stl", tolerance=0.01, angular_tolerance=0.1)
print(p.part.volume, p.part.bounding_box())
