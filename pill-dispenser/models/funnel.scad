// Chute under a slot's drop hole; screws to the underside of the floor and
// guides the pill down into the tray. Print one per tube.
include <common.scad>

H = 30;
module funnel() {
    difference() {
        union() {
            hull() {
                translate([0, 0, H - 2]) cylinder(r = DROP_HOLE_R + 2, h = 2);
                translate([0, -8, 0]) cylinder(r = 12, h = 1);
            }
            translate([0, 0, H - 3]) cylinder(r = DROP_HOLE_R + 8, h = 3);   // screw flange
        }
        hull() {
            translate([0, 0, H - 1.99]) cylinder(r = DROP_HOLE_R, h = 2);
            translate([0, -8, -1]) cylinder(r = 10, h = 1);
        }
        for (a = [0, 120, 240]) rotate(a) translate([DROP_HOLE_R + 5, 0, H - 4]) cylinder(d = 2.8, h = 5);
    }
}

funnel();
