$fn = 32;
difference() {
  translate([-20, -15, 0]) cube([40, 30, 10]);
  translate([0, 0, -1]) cylinder(d = 8.6, h = 12);
  for (x = [15, -15]) translate([x, 0, -1]) cylinder(d = 3.4, h = 12);
}
translate([0, 0, -2.4]) cylinder(d = 8, h = 14.8);
translate([0, 0, 10.4]) cylinder(d = 14, h = 2);
translate([0, 0, -2.4]) cylinder(d = 14, h = 2);
