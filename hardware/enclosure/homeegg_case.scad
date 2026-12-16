// Door status puck for the Waveshare ESP32-S3-Touch-LCD-2.1 (flat glass)
// Egg-shaped front shell, back lid and magnetic wall plate. OpenSCAD 2021 or newer.
// Set `part` (or use the Customizer), render (F6), export STL.
//
// Print notes
//   shell:      front face down on the bed, no supports (the step behind the screen is chamfered)
//   lid:        outside face down
//   wall_plate: wall side down
//   PETG or PLA, 0.2 mm layers, 3 perimeters, 20% infill
//
// Board dimensions from Waveshare's outline drawing: glass 75.00 mm, visible screen 53.28 mm,
// PCB 66.00 mm. The two USB-C ports sit on the PCB edge at the lower corners, angled 45 degrees.
// Still an estimate: the depth of the board (board_stack_h) and the port height (usb_z). Measure those.

/* [Which part] */
part = "all"; // [all, shell, lid, wall_plate]

/* [Display board: measure yours] */
board_d       = 75.0;  // glass diameter (75.00 +/- 0.1 on the drawing; the PCB behind it is 66 mm)
board_stack_h = 11.0;  // front of the glass to the tallest part on the back (estimate)
glass_lip     = 1.5;   // how far the front lip overlaps the glass edge (stays on the black border)
usb_angle     = 317;   // the "UART" USB-C port: lower right seen from the back, lower left from the front
usb_z         = 8.0;   // from the inside of the front face to the USB-C centerline (estimate)
usb_w         = 13.0;  // cable tunnel width
usb_h         = 7.5;   // cable tunnel height

/* [Battery: MakerFocus 2000 mAh, 50 x 33 x 10 mm] */
batt_l = 50;
batt_w = 34;
batt_h = 10;

/* [Egg-shaped top that holds the motion sensor] */
pir_d   = 10.5;        // hole for the AM312 lens; measure your module
top_d   = 30;          // width of the narrow end of the egg
pod_ext = 14;          // how far the egg extends above the round face
edge_r  = 1.5;         // rounding on the front and back edges

/* [Magnets] */
mag_d = 10;
mag_h = 3;
mag_x = 15;

/* [Shell] */
wall         = 2.4;
face_t       = 1.6;
fit          = 0.25;
skin         = 0.6;
slack        = 1.0;
insert_d     = 3.2;    // M2 heat-set insert hole
insert_depth = 4.5;
boss_r       = 2.6;
screw_d      = 2.4;
head_d       = 4.2;

/* [Wall plate] */
plate_t      = 4.5;
wood_screw_d = 3.6;
wood_head_d  = 7.6;

$fn = 120;

// ---------- derived ----------
pocket_d  = board_d + 2*fit;                         // board pocket
outer_d   = pocket_d + 2*wall;
batt_diag = sqrt(pow(batt_l + 2*fit, 2) + pow(batt_w + 2*fit, 2));
rear_d    = batt_diag + 2;                           // cavity behind the board
step      = (pocket_d - rear_d)/2;                   // width of the shelf behind the board
rear_h    = batt_h + slack + 1;
shell_h   = face_t + board_stack_h + rear_h;
lid_t     = mag_h + 0.2 + skin;
window_d  = board_d - 2*glass_lip;
pir_y     = outer_d/2 + 3.35;                   // sensor centre, low in the egg tip
boss_angles = [45, 135, 225, 315];
boss_rad  = (rear_d/2 + pocket_d/2)/2 + 0.6;

echo(str("Puck: ", outer_d, " mm wide, ", outer_d/2 + pod_ext + outer_d/2, " mm tall (egg), ",
         shell_h + lid_t, " mm thick"));
assert(step >= 2*boss_r, "Shelf too narrow for the screw posts: use a smaller battery footprint");

// ---------- outlines ----------
top_y = outer_d/2 + pod_ext - top_d/2;
// egg: smooth hull of the round face and a smaller circle at the top
module outline2d() { hull() { circle(d = outer_d); translate([0, top_y]) circle(d = top_d); } }
// cavity in the narrow end, for the sensor
module pod_inner2d() {
    difference() { offset(delta = -wall) outline2d(); circle(d = pocket_d - 2); translate([-outer_d, -outer_d]) square([2*outer_d, outer_d]); }
}
// solid with softly rounded edges: front edge at z = 0 (and back edge too if both = true)
module rounded_slab(h, both = false) {
    hull() {
        linear_extrude(0.01) offset(delta = -edge_r) outline2d();
        translate([0, 0, edge_r*0.35]) linear_extrude(0.01) offset(delta = -edge_r*0.35) outline2d();
        translate([0, 0, edge_r]) linear_extrude(h - edge_r - (both ? edge_r : 0)) outline2d();
        if (both) {
            translate([0, 0, h - edge_r*0.35]) linear_extrude(0.01) offset(delta = -edge_r*0.35) outline2d();
            translate([0, 0, h - 0.01]) linear_extrude(0.01) offset(delta = -edge_r) outline2d();
        }
    }
}

module boss_positions() { for (a = boss_angles) rotate(a) translate([boss_rad, 0, 0]) children(); }

// ---------- front shell ----------
module shell() {
    difference() {
        rounded_slab(shell_h);
        // board pocket behind the front lip
        translate([0, 0, face_t]) cylinder(d = pocket_d, h = board_stack_h + 0.01);
        // chamfered step down to the battery cavity (prints without supports)
        translate([0, 0, face_t + board_stack_h])
            cylinder(d1 = pocket_d, d2 = rear_d, h = step);
        translate([0, 0, face_t + board_stack_h]) cylinder(d = rear_d, h = rear_h + 1);
        // screen window, chamfered outward
        translate([0, 0, -0.01]) cylinder(h = face_t + 0.02, d1 = window_d + 2*face_t, d2 = window_d);
        // sensor pod cavity and its window
        translate([0, 0, face_t]) linear_extrude(shell_h) pod_inner2d();
        translate([0, pir_y, -0.01]) cylinder(d = pir_d, h = face_t + 0.02);
        // wire passage from the pod into the battery cavity
        translate([-3, rear_d/2 - 2, face_t + board_stack_h]) cube([6, outer_d/2 - rear_d/2 + 4, rear_h + 1]);
        // USB-C cable tunnel
        rotate(usb_angle) translate([pocket_d/2 - 3, -usb_w/2, face_t + usb_z - usb_h/2])
            cube([wall + 6, usb_w, usb_h]);
        // heat-set insert holes in the shelf, from the open back
        boss_positions() translate([0, 0, shell_h - insert_depth]) cylinder(d = insert_d, h = insert_depth + 0.1);
    }
}

// ---------- back lid ----------
module lid() {
    difference() {
        rounded_slab(lid_t);
        boss_positions() {
            translate([0, 0, -0.01]) cylinder(d = screw_d, h = lid_t + 1);
            translate([0, 0, -0.01]) cylinder(d1 = head_d, d2 = screw_d, h = (head_d - screw_d)/2);
        }
        for (x = [-mag_x, mag_x]) translate([x, 0, skin]) cylinder(d = mag_d + 0.2, h = lid_t);
    }
}

// ---------- wall plate ----------
module wall_plate() {
    difference() {
        linear_extrude(plate_t) offset(delta = -4) outline2d();
        for (x = [-mag_x, mag_x])
            translate([x, 0, plate_t - mag_h - 0.2]) cylinder(d = mag_d + 0.2, h = mag_h + 1);
        for (y = [-18, 18]) translate([0, y, 0]) {
            translate([0, 0, -0.01]) cylinder(d = wood_screw_d, h = plate_t + 1);
            translate([0, 0, plate_t - (wood_head_d - wood_screw_d)/2])
                cylinder(d1 = wood_screw_d, d2 = wood_head_d, h = (wood_head_d - wood_screw_d)/2 + 0.01);
        }
    }
}

// ---------- layout ----------
if (part == "shell") shell();
else if (part == "lid") lid();
else if (part == "wall_plate") wall_plate();
else {
    shell();
    translate([outer_d + 10, 0, 0]) lid();
    translate([2*(outer_d + 10), 0, 0]) wall_plate();
}
