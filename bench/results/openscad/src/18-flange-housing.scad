$fn=96;
function arc(c,r,a0,a1,n=24)=[for(i=[0:n]) let(a=a0+(a1-a0)*i/n) [c[0]+r*cos(a),c[1]+r*sin(a)]];
difference(){
  rotate_extrude() polygon(concat([[11,0],[35,0],[35,6],[23,6]],arc([23,9],3,270,180),[[20,28],[15,28],[15,20],[11,20]]));
  for(i=[0:5]) rotate([0,0,i*60]) translate([29,0,-1]) cylinder(d=5.5,h=8,$fn=48);
  for(a=[0,90,270]) rotate([0,0,a]) translate([0,0,14]) rotate([0,90,0]) cylinder(d=3.3,h=25,$fn=48);
}
