from build123d import *
with BuildPart() as p:
    with BuildSketch(Plane.XY):
        Circle(15)
    with BuildSketch(Plane.XY.offset(25)):
        with Locations((0,10)):
            Circle(8)
    loft(ruled=True)
    with Locations((0,8,0)):
        Cylinder(3, 25, align=(Align.CENTER,Align.CENTER,Align.MIN), mode=Mode.SUBTRACT)
export_stl(p.part, "../stl/12-offset-funnel.stl", tolerance=0.01, angular_tolerance=0.1)
print(p.part.volume, p.part.bounding_box())
