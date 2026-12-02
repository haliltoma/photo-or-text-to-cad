$fn=64;
difference(){
  union(){
    translate([0,-15,0]) cube([40,30,3]);
    translate([0,-15,0]) cube([3,30,40]);
  }
  for(y=[-8,8]) translate([25,y,-1]) cylinder(d=5,h=5);
  for(y=[-8,8]) translate([-1,y,25]) rotate([0,90,0]) cylinder(d=5,h=5);
}
