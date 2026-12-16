// The tube for medicine i. It drops into the collar of any slot; its bottom
// edge sits just above the disc and holds back the next pill.
include <common.scad>
include <generated/settings.scad>
i = 1;

module tube(i) { tube_row(TUBES[i - 1]); }

// Printed standing on its bottom (z = 0 is the bottom edge).
module tube_row(r) {
    // z here is measured from the floor top (where the disc slides)
    bottom = p_depth(r) + EDGE_GAP;
    flange_z = COLLAR_Z + COLLAR_T - FLOOR_TOP;
    top = TUBE_TOP - FLOOR_TOP;
    il = t_l(r); iw = t_w(r);
    translate([0, 0, -bottom]) difference() {
        translate([0, 0, bottom]) union() {
            cylinder(r = SOCKET_R, h = top - bottom);
            translate([0, 0, flange_z - bottom]) cylinder(r = FLANGE_R, h = 2);
        }
        translate([0, 0, -1]) linear_extrude(top + 2) outline(t_shape(r), il, iw);
        // 45° bevel on the outside of the bottom, so the inner lip is the edge
        translate([0, 0, bottom - 0.01])
            difference() {
                cylinder(r = SOCKET_R + 1, h = 3);
                cylinder(r1 = max(il, iw) / 2 + 0.6, r2 = max(il, iw) / 2 + 3.6, h = 3);
            }
        if (edge(r) == "flap") {
            // exit side is -x: open the wall bottom and cut a slot for the flap
            translate([-SOCKET_R - 1, -iw / 2 - 1, bottom - 0.01])
                cube([SOCKET_R + 1 - il / 2 + 2, iw + 2, 4]);
            translate([-il / 2 - 1.75, -iw / 2 - 1.5, bottom - 0.01])
                cube([1.5, iw + 3, 14]);
        }
    }
}

tube(i);
