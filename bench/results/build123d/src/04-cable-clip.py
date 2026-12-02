from build123d import *
with BuildPart() as p:
    Cylinder(6, 8, align=(Align.CENTER, Align.CENTER, Align.MIN))
    with Locations((0,-10.5,0)):
        Box(20, 11, 3, align=(Align.CENTER, Align.CENTER, Align.MIN))
    # inner bore and opening
    Cylinder(4, 8, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)
    with Locations((0,5,0)):
        Box(6, 10, 8, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)
    with Locations((0,-11,0)):
        Hole(2)
export_stl(p.part, "../stl/04-cable-clip.stl", tolerance=0.01, angular_tolerance=0.1)
print(p.part.volume, p.part.bounding_box())
