$fn=64;
// Path sweep built from segments: straight cylinders + 90-degree torus sectors.
module arc90(){ rotate([90,0,0]) rotate_extrude(angle=90,$fn=128) translate([10,0]) circle(d=8,$fn=48); }
difference(){
union(){
  for(s=[-1,1]) translate([s*30,0,0]) cylinder(d=8,h=15,$fn=48);
  translate([-20,0,15]) mirror([1,0,0]) arc90();
  translate([20,0,15]) arc90();
  translate([-20,0,25]) rotate([0,90,0]) cylinder(d=8,h=40,$fn=48);
  translate([-45,-7,0]) cube([30,14,3]);
  translate([15,-7,0]) cube([30,14,3]);
}
  for(x=[-39,-21,21,39]) translate([x,0,-1]) cylinder(d=4,h=5,$fn=48);
}
