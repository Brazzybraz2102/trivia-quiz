// One slot of the machine. Print one per tube; slots bolt together side by
// side through the M3 holes in their side walls.
include <common.scad>

module body() {
    difference() {
        union() {
            // floor slab (the disc slides on its top)
            translate([-MODULE_W / 2, -MODULE_D / 2, FLOOR_BOTTOM])
                cube([MODULE_W, MODULE_D, FLOOR_TOP - FLOOR_BOTTOM]);
            // wall around the disc
            translate([0, 0, FLOOR_TOP]) difference() {
                cylinder(r = WELL_R + 1.5, h = WELL_TOP - FLOOR_TOP);
                translate([0, 0, -1]) cylinder(r = WELL_R, h = 100);
            }
            // collar bridge across the back half, holding the tube
            translate([0, 0, COLLAR_Z]) intersection() {
                cylinder(r = WELL_R + 1.5, h = COLLAR_T);
                translate([-WELL_R - 2, 2, 0]) cube([2 * WELL_R + 4, WELL_R + 2, COLLAR_T]);
            }
            // back legs and side walls (front left open for the tray)
            for (sx = [-1, 1]) translate([sx > 0 ? MODULE_W / 2 - 4 : -MODULE_W / 2, 0, FLOOR_BOTTOM - LEG_H])
                cube([4, MODULE_D / 2, LEG_H]);
            translate([-MODULE_W / 2, MODULE_D / 2 - 4, FLOOR_BOTTOM - LEG_H])
                cube([MODULE_W, 4, LEG_H]);
        }
        // tube socket through the collar
        translate([0, POCKET_R, COLLAR_Z - 1]) cylinder(r = SOCKET_R + 0.3, h = COLLAR_T + 2);
        // drop hole
        translate([0, -POCKET_R, FLOOR_BOTTOM - 1]) cylinder(r = DROP_HOLE_R, h = 20);
        // servo: body through the floor, recess for horn under the disc hub
        translate([SERVO_SHAFT_OFFSET - SERVO_L / 2, -SERVO_W / 2, FLOOR_BOTTOM - 1])
            cube([SERVO_L, SERVO_W, 20]);
        translate([0, 0, FLOOR_TOP - 3]) cylinder(r = 12, h = 4);
        for (sx = [-1, 1]) translate([SERVO_SHAFT_OFFSET + sx * SERVO_HOLE_SPACING / 2, 0, FLOOR_BOTTOM - 1])
            cylinder(d = 1.8, h = 8);   // M2 self-tapping screws from below
        // M3 holes to bolt slots together (side walls and floor edge)
        for (sx = [-1, 1], y = [10, 40], z = [FLOOR_BOTTOM - 15, FLOOR_BOTTOM - 45])
            translate([sx * MODULE_W / 2, y, z]) rotate([0, 90, 0]) cylinder(d = 3.3, h = 10, center = true);
        for (sx = [-1, 1], y = [-40, 0]) translate([sx * MODULE_W / 2, y, (FLOOR_TOP + FLOOR_BOTTOM) / 2])
            rotate([0, 90, 0]) cylinder(d = 3.3, h = 10, center = true);
        // funnel screw holes
        for (a = [0, 120, 240]) translate([0, -POCKET_R, 0]) rotate(a) translate([DROP_HOLE_R + 5, 0, FLOOR_BOTTOM - 1])
            cylinder(d = 2.2, h = 8);   // M2.5 self-tapping
        // window in the back wall for servo and button wires
        translate([-15, MODULE_D / 2 - 5, FLOOR_BOTTOM - 20]) cube([30, 6, 14]);
    }
}

body();
