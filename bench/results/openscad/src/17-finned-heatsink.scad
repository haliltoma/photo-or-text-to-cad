$fn=64;
module fp(){ // fillet profile: x=outset, y=height
  difference(){ translate([0,-0.01]) square([2,2.01]); translate([2,2]) circle(r=2,$fn=96); }
}
module fillet_ring(w,l){ // fin footprint w (x) by l (y), centered
  for(sx=[-1,1]) translate([sx*w/2,0,0]) mirror([sx<0?1:0,0,0]) rotate([90,0,0]) linear_extrude(l,center=true) fp();
  for(sy=[-1,1]) translate([0,sy*l/2,0]) rotate([0,0,sy*90]) rotate([90,0,0]) linear_extrude(w,center=true) fp();
  for(sx=[-1,1],sy=[-1,1]) translate([sx*w/2,sy*l/2,0]) rotate([0,0,(sx>0? (sy>0?0:270) : (sy>0?90:180))]) rotate_extrude(angle=90,$fn=96) fp();
}
difference(){
  union(){
    hull() for(x=[-21,21],y=[-21,21]) translate([x,y,0]) cylinder(r=4,h=4);
    for(x=[-21:7:21]) translate([x,0,4]){
      translate([-1,-15,-0.01]) cube([2,30,20.01]);
      fillet_ring(2,30);
    }
  }
  for(x=[-21,21],y=[-21,21]) translate([x,y,-1]) cylinder(d=3.5,h=6);
}
