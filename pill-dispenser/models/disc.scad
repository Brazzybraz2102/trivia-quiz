// The turning disc for tube i. The pocket goes right through the thin plate;
// the floor below the disc is the pocket's bottom, and the drop hole lets
// the pill fall when the pocket reaches the front.
include <common.scad>
include <generated/settings.scad>
i = 1;

module disc(i) { disc_row(TUBES[i - 1]); }

module disc_row(r) {
    plate = p_depth(r);
    full = d_thick(r);
    difference() {
        union() {
            cylinder(r = PLATE_R, h = plate);
            difference() {                          // stiffening rim
                cylinder(r = DISC_R, h = full);
                translate([0, 0, -1]) cylinder(r = PLATE_R, h = full + 2);
            }
            cylinder(r = HUB_R, h = full);          // hub for the servo horn
        }
        translate([0, POCKET_R, -1])
            linear_extrude(plate + 2) outline(p_shape(r), p_l(r), p_w(r));
        translate([0, 0, -1]) cylinder(d = 5, h = full + 2);   // horn screw
        translate([-HORN_SLOT[0] / 2, -HORN_SLOT[1] / 2, -0.01])
            cube([HORN_SLOT[0], HORN_SLOT[1], HORN_SLOT[2]]);
    }
}

disc(i);
