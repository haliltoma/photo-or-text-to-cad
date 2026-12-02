$fn = 32;
corners = [[31, 21], [-31, 21], [31, -21], [-31, -21]];
difference() {
  union() {
    difference() {
      hull() for (c = corners) translate([c[0], c[1], 0]) rotate_extrude()
        hull() { square([2.5, 0.001]); translate([2.5, 1.5]) circle(1.5); translate([0, 1.5]) square([4, 20.5]); }
      hull() for (c = corners) translate([c[0], c[1], 1.6]) cylinder(r = 2.8, h = 22);
    }
    for (x = [12, -12]) translate([x - 0.6, -24.5, 1.5]) cube([1.2, 49, 10.5]);
    for (c = corners) translate([c[0], c[1], 1.5]) cylinder(d = 7, h = 14.5);
  }
  for (c = corners) translate([c[0], c[1], 6]) cylinder(d = 2.5, h = 11);
  for (x = [-15, -9, -3, 3, 9, 15]) translate([x - 0.8, -26, 7]) cube([1.6, 52, 12]);
}
