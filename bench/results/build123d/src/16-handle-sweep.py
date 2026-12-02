from build123d import *
with BuildLine() as path:
    Line((-30,0),(-30,15))
    CenterArc((-20,15), 10, 180, -90)
    Line((-20,25),(20,25))
    CenterArc((20,15), 10, 90, -90)
    Line((30,15),(30,0))
with BuildPart() as p:
    with BuildSketch(Plane(origin=(-30,0,0), z_dir=(0,0,1))):
        Circle(4)
    sweep(path=path.wire().rotate(Axis.X, 90))
    with Locations((-30,0,1.5),(30,0,1.5)):
        Box(30, 14, 3)
    with Locations((21,0,3),(39,0,3),(-21,0,3),(-39,0,3)):
        Cylinder(2, 3, align=(Align.CENTER,Align.CENTER,Align.MAX), mode=Mode.SUBTRACT)
export_stl(p.part, "../stl/16-handle-sweep.stl", tolerance=0.01, angular_tolerance=0.1)
print(p.part.volume, p.part.bounding_box(), len(p.part.solids()))
