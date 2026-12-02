$fn=64;
difference(){
  translate([-30,-20,0]) cube([60,40,6]);
  for(x=[-24,24],y=[-14,14]) translate([x,y,0]){
    translate([0,0,-1]) cylinder(d=4.5,h=8);
    translate([0,0,3.75]) cylinder(d1=4.5,d2=11,h=3.25);
  }
}
