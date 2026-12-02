$fn=96;
difference(){
  rotate_extrude() polygon(concat([[0,0],[15,0],[15,15]],[for(i=[0:24]) let(a=i*90/24) [12+3*cos(a),15+3*sin(a)]],[[0,18]]));
  for(i=[0:11]) rotate([0,0,i*30]) translate([15,0,-1]) cylinder(d=3,h=20,$fn=48);
  translate([0,0,-1]) intersection(){ cylinder(d=8,h=13); translate([-10,-10,0]) cube([12.5,20,13]); }
  translate([0,0,36.5]) sphere(r=20,$fn=180);
}
