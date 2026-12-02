// loft as the hull of consecutive (thin) rounded-square slabs, as the task text allows.
$fn = 32;
module rr(s, r, z) { translate([0, 0, z]) linear_extrude(0.001) offset(r = r) square(s - 2 * r, center = true); }
module duct(sec) { for (i = [0 : len(sec) - 2]) hull() { rr(sec[i][1], sec[i][2], sec[i][0]); rr(sec[i + 1][1], sec[i + 1][2], sec[i + 1][0]); } }
difference() {
  union() {
    duct([[0, 40, 4], [15, 34, 10], [30, 28, 13.5]]);
    translate([0, 0, -3]) linear_extrude(3) offset(r = 4) square(48, center = true);
  }
  duct([[-4, 36, 2], [0, 36, 2], [15, 30, 8], [30, 24, 11.5], [30.5, 23.8, 11.617]]);
  for (x = [24, -24], y = [24, -24]) translate([x, y, -4]) cylinder(d = 4.5, h = 6);
}
