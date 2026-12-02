from build123d import *
with BuildPart() as p:
    with BuildSketch(Plane.YZ):
        Polygon((0,0),(90,0),(90,14),(80,14),(80,6),(30,6),(10,60),(0,60), align=None)
    extrude(amount=35, both=True)
    sel = [e for e in p.edges().filter_by(Axis.Z)
           if abs(e.center().Y-90)<.01 and abs(abs(e.center().X)-35)<.01]
    assert len(sel) == 2
    fillet(sel, 5)
    with Locations((0,55,3)):
        Box(14, 20, 6, mode=Mode.SUBTRACT)
export_stl(p.part, "../stl/15-phone-stand.stl", tolerance=0.01, angular_tolerance=0.1)
print(p.part.volume, p.part.bounding_box(), len(p.part.solids()))
