$fn = 32;
pitch = (90 - 2 * 11) / 5;
difference() {
  union() {
    translate([-45, 0, 0]) cube([90, 40, 6]);
    translate([-45, 0, 0]) cube([90, 6, 34]);
    for (x = [28, -32]) translate([x, 0, 0]) rotate([90, 0, 90]) linear_extrude(4) polygon([[6, 6], [26, 6], [6, 26]]);
    translate([0, 20, 6]) cylinder(d = 24, h = 8);
    translate([45, 12, 0]) cube([10, 12, 6]);
  }
  for (i = [0:5]) translate([-34 + i * pitch, 34, -1]) cylinder(d = 5, h = 8);
  for (x = [-22, 0, 22]) translate([x, -1, 34 - 12]) rotate([-90, 0, 0]) cylinder(d = 6, h = 8);
  translate([0, 20, -1]) cylinder(d = 10, h = 16);
  for (a = [90, 210, 330]) translate([9 * cos(a), 20 + 9 * sin(a), -1]) cylinder(d = 3.4, h = 16);
  translate([50, 18, -1]) cylinder(d = 5, h = 8);
}
