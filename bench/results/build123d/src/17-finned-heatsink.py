from build123d import *
with BuildPart() as p:
    with BuildSketch():
        RectangleRounded(50, 50, 4)
    extrude(amount=4)
    with Locations(*[(x, 0, 14) for x in (-21,-14,-7,0,7,14,21)]):
        Box(2, 30, 20)
    sel = [e for e in p.edges()
           if abs(e.center().Z-4)<.01 and abs(e.center().X)<=22.01 and abs(e.center().Y)<=15.01]
    assert len(sel) == 28, len(sel)
    fillet(sel, 2)
    with Locations((21,21,4),(-21,21,4),(21,-21,4),(-21,-21,4)):
        Cylinder(1.75, 4, align=(Align.CENTER,Align.CENTER,Align.MAX), mode=Mode.SUBTRACT)
export_stl(p.part, "../stl/17-finned-heatsink.stl", tolerance=0.01, angular_tolerance=0.1)
print(p.part.volume, p.part.bounding_box(), len(p.part.solids()))
