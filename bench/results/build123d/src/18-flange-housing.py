from build123d import *
with BuildPart() as p:
    with BuildSketch(Plane.XZ):
        Polygon((11,0),(35,0),(35,6),(20,6),(20,28),(15,28),(15,20),(11,20), align=None)
    revolve(axis=Axis.Z)
    sel = [e for e in p.edges() if e.geom_type == GeomType.CIRCLE
           and abs(e.radius-20)<.01 and abs(e.center().Z-6)<.01]
    assert len(sel) == 1, len(sel)
    fillet(sel, 3)
    with PolarLocations(29, 6):
        Cylinder(2.75, 6, align=(Align.CENTER,Align.CENTER,Align.MIN), mode=Mode.SUBTRACT)
    for ang in (0, 90, 270):
        with Locations(Rot(Z=ang) * Pos(12.5, 0, 14)):
            Cylinder(1.65, 25, rotation=(0,90,0), mode=Mode.SUBTRACT)
export_stl(p.part, "../stl/18-flange-housing.stl", tolerance=0.01, angular_tolerance=0.1)
print(p.part.volume, p.part.bounding_box(), len(p.part.solids()))
