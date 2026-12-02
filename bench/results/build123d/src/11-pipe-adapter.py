from build123d import *
pts = [(9,0),(14,0),(14,12),(9,22),(9,28),(7.5,28),(7.5,30),(9,30),(9,34),(6,34),(6,8),(9,8)]
with BuildPart() as p:
    with BuildSketch(Plane.XZ):
        Polygon(*pts, align=None)
    revolve(axis=Axis.Z)
export_stl(p.part, "../stl/11-pipe-adapter.stl", tolerance=0.01, angular_tolerance=0.1)
print(p.part.volume, p.part.bounding_box())
