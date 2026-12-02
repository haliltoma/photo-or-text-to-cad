$fn=64;
module rr(x,y,r){ offset(r=r) square([2*(x-r),2*(y-r)],center=true); }
difference(){
  union(){
    difference(){
      linear_extrude(25) rr(30,20,4);
      translate([0,0,2]) linear_extrude(24) rr(28,18,2);
      translate([27,-6,10]) cube([4,12,6]);
    }
    for(x=[-22,22],y=[-12,12]) translate([x,y,1.9]) cylinder(d=6,h=12-1.9);
  }
  for(x=[-22,22],y=[-12,12]) translate([x,y,4]) cylinder(d=2.5,h=9);
}
