$fn=64;
module rr(x,y,r){ offset(r=r) square([2*(x-r),2*(y-r)],center=true); }
difference(){
  union(){
    linear_extrude(2) rr(30,20,4);
    translate([0,0,1.9]) linear_extrude(3.1+0) difference(){ rr(27.8,17.8,1.8); rr(26.6,16.6,0.6); }
  }
  for(x=[-22,22],y=[-12,12]) translate([x,y,-1]) cylinder(d=3.2,h=4);
  for(y=[-6,0,6]) translate([-10,y-1,-1]) cube([20,2,4]);
}
