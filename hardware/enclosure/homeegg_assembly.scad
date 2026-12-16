use <homeegg_case.scad>
$fn=96;
face_t=1.6; stack=11; batt_h=10; mag_h=3; skin=0.6; mag_x=15;
pocket_d=75.5; outer_d=pocket_d+4.8; rear_h=batt_h+2; shell_h=face_t+stack+rear_h; lid_t=mag_h+0.8; plate_t=4.5;
pir_y=outer_d/2+3.35;
explode=0; e=explode; show_back=true;
module board(){
  color("#151515") translate([0,0,face_t]) cylinder(d=75,h=3);                 // glass
  color("#1f4f8a") translate([0,0,face_t+5]) cylinder(d=66,h=1.6);             // PCB, 66 mm
  color("#151515") translate([0,0,face_t+3]) cylinder(d=72,h=2);               // LCD module
  color("#3b3b3b") translate([0,0,face_t+6.6]) cylinder(d=40,h=2.5);           // components
  color("#c9c9c9") for(ang=[223,317]) rotate(ang) translate([26,-4.5,face_t+8-1.65]) cube([7.35,9,3.3]); // USB-C ports
  color("#f2f2f2") translate([-24,1,face_t+6.6]) cube([8,5,3]);               // battery socket
  color("#f2f2f2") rotate(130) translate([22,-6,face_t+6.6]) cube([4,12,3]);   // 12-pin socket
  // screen art
  color("#E24B4A") translate([0,0,face_t-0.03]) difference(){ cylinder(d=50,h=0.05); cylinder(d=44,h=0.3,center=true); }
  color("#E24B4A") translate([-7,-6,face_t-0.03]) cube([14,11,0.05]);
  color("#E24B4A") translate([0,5,face_t-0.03]) difference(){ cylinder(d=12,h=0.05); cylinder(d=7,h=0.3,center=true); translate([-7,-7,-1]) cube([14,7,2]); }
}
module pir(){ translate([0,pir_y,0]){
  color("#f5f5f0") translate([0,0,0.4]) sphere(d=9.4);
  color("#f5f5f0") translate([0,0,2.2]) cylinder(d=9.6,h=3);
  color("#2a7a3a") translate([-5,-4,5.2]) cube([10,8,1.2]); } }
module plug(){ color("#5E5E5E") rotate(317) translate([33.4,-6,face_t+8-3.25]) cube([24,12,6.5]); }
module battery(){ color("#d9a43a") translate([-25,-17,face_t+stack+0.5]) cube([50,34,batt_h-0.6]); }
module magnets(z){ color("#9aa3ad") for(x=[-mag_x,mag_x]) translate([x,0,z]) cylinder(d=10,h=mag_h); }
translate([0,0,-e*45]) color("#3D6FA8", e>0?0.55:1) shell();
board(); translate([0,0,-e*25]) pir(); if (e==0) plug();
if (show_back) translate([0,0,e*32]) battery();
if (show_back) translate([0,0,e*58]) { color("#3D6FA8") translate([0,0,shell_h+lid_t]) mirror([0,0,1]) lid(); magnets(shell_h); }
if (show_back) translate([0,0,e*82]) { color("#8a8f98") translate([0,0,shell_h+lid_t+plate_t]) mirror([0,0,1]) wall_plate(); magnets(shell_h+lid_t); }
