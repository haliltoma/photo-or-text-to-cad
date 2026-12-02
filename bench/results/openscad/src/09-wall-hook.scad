$fn=64;
module fillet(r){ difference(){ square(r); translate([r,r]) circle(r); } }
module prof(){
  square([4,40]);
  square([32,5]);
  translate([26,0]) square([6,20]);
  translate([4,5]) fillet(4);
  translate([22,5]) mirror([1,0]) translate([-4,0]) fillet(4);
}
difference(){
  translate([0,10,0]) rotate([90,0,0]) linear_extrude(20) prof();
  for(z=[12,32]) translate([-1,0,z]) rotate([0,90,0]) cylinder(d=4,h=6);
}
