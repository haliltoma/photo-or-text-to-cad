$fn = 32;
difference() {
  hull() for (x = [-27, 27], y = [-17, 17]) translate([x, y, 0]) cylinder(r = 3, h = 4);
  translate([0, -21, 2]) rotate([-90, 0, 0]) cylinder(r = 1.5, h = 42);
  translate([-1.5, -21, 2]) cube([3, 42, 3]);
  for (x = [20, -20], y = [10, -10]) translate([x, y, -1]) cylinder(d = 4, h = 6);
}
