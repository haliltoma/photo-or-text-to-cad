$fn=64;
difference(){
  union(){
    cylinder(d=12,h=8);
    translate([-10,-16,0]) cube([20,11,3]);
  }
  translate([0,0,-1]) cylinder(d=8,h=10);
  translate([-3,0,-1]) cube([6,10,10]);
  translate([0,-11,-1]) cylinder(d=4,h=5);
}
