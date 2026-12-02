$fn=64;
difference(){
  union(){
    translate([-30,-20,0]) cube([60,40,4]);
    translate([-30,-20,0]) cube([60,4,40]);
    for(x=[-16.5,13.5]) translate([x,0,0]) rotate([90,0,90]) linear_extrude(3)
      polygon([[-16.01,3.99],[14,3.99],[-16.01,34]]);
  }
  for(x=[-22,22]) translate([x,8,-1]) cylinder(d=5,h=6);
  for(x=[-22,22]) translate([x,-21,28]) rotate([-90,0,0]) cylinder(d=5,h=6);
}
