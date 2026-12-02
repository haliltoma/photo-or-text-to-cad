$fn=64;
function arc(c,r,a0,a1,n=16)=[for(i=[0:n]) let(a=a0+(a1-a0)*i/n) [c[0]+r*cos(a),c[1]+r*sin(a)]];
module corner(R,rb,top,z0){ // profile: radius R, bottom fillet rb, concentric axis
  rotate_extrude() polygon(concat([[0,z0]],arc([R-rb,z0+rb],rb,-90,0),[[R,top],[0,top]]));
}
module solidbody(R,rb,z0,top){
  hull() for(x=[-30,30],y=[-20,20]) translate([x,y,0]) corner(R,rb,top,z0);
}
difference(){
  union(){
    difference(){
      solidbody(5,3,0,30);
      solidbody(3,1,2,31);
    }
    for(x=[-24,24],y=[-14,14]) translate([x,y,1.9]) cylinder(d=7,h=14-1.9);
  }
  for(x=[-24,24],y=[-14,14]) translate([x,y,4]) cylinder(d=2.8,h=11);
  for(x=[-20:8:20]) translate([x-1,22,9]) cube([2,4,12]);
}
