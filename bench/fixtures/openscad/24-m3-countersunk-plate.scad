$fn = 32;
difference() {
  translate([-35, -20, 0]) cube([70, 40, 6]);
  for (y = [10, -10]) translate([-25, y, 0]) {
    translate([0, 0, -1]) cylinder(d = 3.4, h = 8);
    translate([0, 0, 6 - (6.7 - 3.4) / 2]) cylinder(r1 = 1.7, r2 = 3.35 + 0.1, h = (6.7 - 3.4) / 2 + 0.1);
  }
  translate([0, 0, -1]) cylinder(d = 4.5, h = 8);
  translate([0, 0, -0.1]) cylinder(r = 3.6 / cos(30), h = 3.6, $fn = 6);
  hull() for (y = [-4, 4]) translate([25, y, -1]) cylinder(d = 5.5, h = 8);
}
