$fn = 32;
function tdir(t, p) = [sin(t) * cos(p), sin(t) * sin(p), -cos(t)];
module drill(e, d, r) {
  translate(e) rotate([0, acos(d[2]), atan2(d[1], d[0])]) translate([0, 0, -12]) cylinder(r = r, h = 120);
}
difference() {
  translate([-25, -25, 0]) cube([50, 50, 30]);
  drill([-16, -14, 30], tdir(22, 40), 2.5);
  drill([18, -16, 30], tdir(28, 145), 2.5);
  drill([-10, 15, 30], tdir(16, -80), 2.5);
  drill([-25, -4, 24], [cos(-30) * cos(15), cos(-30) * sin(15), sin(-30)], 2.5);
}
