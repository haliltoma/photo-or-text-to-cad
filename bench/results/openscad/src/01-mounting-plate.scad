$fn=64;
difference(){
  hull() for(x=[-35,35],y=[-20,20]) translate([x,y,0]) cylinder(r=5,h=4);
  for(x=[-32,32],y=[-17,17]) translate([x,y,-1]) cylinder(d=5,h=6);
}
