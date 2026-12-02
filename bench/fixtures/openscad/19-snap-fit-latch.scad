// Independent OpenSCAD model of part 19, written from parts/19-snap-fit-latch.md only.
// $fn = 32: the coarsest mesh the benchmark protocol allows. Used to prove the referee does not
// reject an honest modeller mesh.
$fn = 32;
difference() {
  union() {
    translate([-25, -15, 0]) cube([50, 30, 5]);
    translate([-1, -5, 5]) cube([2, 10, 16]);
    translate([0, 5, 0]) rotate([90, 0, 0]) linear_extrude(10) polygon([[1, 18], [2.5, 18], [2.5, 19], [1, 21]]);
    for (s = [-1, 1]) translate([0, 5, 0]) rotate([90, 0, 0]) linear_extrude(10)
      difference() { translate([s > 0 ? 1 : -2, 5]) square([1, 1]); translate([s * 2, 6]) circle(1); }
  }
  for (x = [18, -18]) translate([x, 0, -1]) cylinder(r = 2, h = 7);
}
