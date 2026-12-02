$fn=96;
difference(){
  multmatrix([[1,0,0,0],[0,1,0.4,0],[0,0,1,0],[0,0,0,1]]) cylinder(r1=15,r2=8,h=25);
  translate([0,8,-1]) cylinder(d=6,h=27);
}
