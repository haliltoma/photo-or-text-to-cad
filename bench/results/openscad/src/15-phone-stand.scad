$fn=64;
difference(){
  intersection(){
    translate([-35,0,0]) rotate([90,0,90]) linear_extrude(70) polygon([[0,0],[90,0],[90,14],[80,14],[80,6],[30,6],[10,60],[0,60]]);
    translate([0,0,-1]) linear_extrude(70) hull(){
      translate([-35,0]) square([70,1]);
      for(x=[-30,30]) translate([x,85]) circle(r=5);
    }
  }
  translate([-7,45,-1]) cube([14,20,7]);
}
