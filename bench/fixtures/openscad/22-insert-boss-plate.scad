$fn = 32;
difference() {
  union() {
    translate([-30, -20, 0]) cube([60, 40, 3]);
    for (x = [-15, 15]) translate([x, 0, 3]) {
      cylinder(d = 9, h = 10);
      rotate_extrude() difference() { translate([4.5, 0]) square([1.5, 1.5]); translate([6, 1.5]) circle(r = 1.5); }
    }
  }
  for (x = [-25, 25], y = [-15, 15]) translate([x, y, -1]) cylinder(d = 3.4, h = 5);
  translate([-15, 0, 7]) cylinder(d = 4.2, h = 7);
  translate([-15, 0, 12.6]) cylinder(r1 = 2.1, r2 = 2.6, h = 0.5);
  translate([-15, 0, 5]) cylinder(d = 2.5, h = 2.1);
  translate([15, 0, 5]) cylinder(d = 2.5, h = 9);
}
