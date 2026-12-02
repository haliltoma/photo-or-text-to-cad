$fn=64;
difference(){
  translate([-20,-15,0]) cube([40,30,12]);
  translate([0,0,4]) linear_extrude(9) offset(r=2) square([20,10],center=true);
  for(x=[-16.5,16.5],y=[-9,9]) translate([x,y,-1]) cylinder(d=4,h=14);
}
