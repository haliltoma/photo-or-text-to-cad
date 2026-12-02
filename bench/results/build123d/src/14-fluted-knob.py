from build123d import *
with BuildPart() as p:
    Cylinder(15, 18, align=(Align.CENTER, Align.CENTER, Align.MIN))
    fillet(p.faces().sort_by(Axis.Z)[-1].edges(), 3)
    with PolarLocations(15, 12):
        Cylinder(1.5, 18, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)
    with BuildSketch(Plane.XY):
        Circle(4)
        with Locations((2.5 + 5, 0)):
            Rectangle(10, 10, mode=Mode.SUBTRACT)
    extrude(amount=12, mode=Mode.SUBTRACT)
    # sphere with poles on the X axis (a pole inside the cut breaks tessellation)
    dimple = Solid.make_sphere(20, Plane.YZ, -90, 90, 360).moved(Location((0, 0, 36.5)))
    add(dimple, mode=Mode.SUBTRACT)
export_stl(p.part, "../stl/14-fluted-knob.stl", tolerance=0.01, angular_tolerance=0.1)
print(p.part.volume, p.part.bounding_box(), len(p.part.solids()))
