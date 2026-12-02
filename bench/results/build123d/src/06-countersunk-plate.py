from build123d import *
with BuildPart() as p:
    Box(60, 40, 6, align=(Align.CENTER, Align.CENTER, Align.MIN))
    with Locations((24,14,6),(-24,14,6),(24,-14,6),(-24,-14,6)):
        CounterSinkHole(2.25, 4.5, depth=6, counter_sink_angle=90)
export_stl(p.part, "../stl/06-countersunk-plate.stl", tolerance=0.01, angular_tolerance=0.1)
print(p.part.volume, p.part.bounding_box())
