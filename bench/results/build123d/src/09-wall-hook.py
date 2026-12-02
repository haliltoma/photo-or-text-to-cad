from build123d import *
with BuildPart() as p:
    with BuildSketch(Plane.XZ):
        Polygon((0,0),(32,0),(32,20),(26,20),(26,5),(4,5),(4,40),(0,40), align=None)
    extrude(amount=10, both=True)
    sel = [e for e in p.edges().filter_by(Axis.Y)
           if (abs(e.center().X-4)<.01 or abs(e.center().X-26)<.01) and abs(e.center().Z-5)<.01]
    assert len(sel) == 2
    fillet(sel, 4)
    with Locations((0,0,12),(0,0,32)):
        Cylinder(2, 10, rotation=(0,90,0), mode=Mode.SUBTRACT)
export_stl(p.part, "../stl/09-wall-hook.stl", tolerance=0.01, angular_tolerance=0.1)
print(p.part.volume, p.part.bounding_box())
