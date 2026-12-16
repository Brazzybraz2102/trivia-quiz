// Front button panel: one 12 mm push button per tube, plus holes to screw an
// Arduino Nano to the back. Mount it on the front of the slot row.
include <common.scad>
include <generated/settings.scad>

module panel() {
    W = BUTTON_PITCH * TUBE_COUNT + 30; D = 60; T = 3;
    difference() {
        cube([W, D, T]);
        for (n = [0 : TUBE_COUNT - 1])
            translate([15 + BUTTON_PITCH * (n + 0.5), 20, -1]) cylinder(d = BUTTON_HOLE_D, h = T + 2);
        // Arduino Nano (43 x 18 mm) standoff holes
        for (x = [0, 38.1], y = [0, 15.2]) translate([W / 2 - 19 + x, 38 + y, -1]) cylinder(d = 2.5, h = T + 2);
        // screw holes to mount the panel
        for (x = [5, W - 5], y = [5, D - 5]) translate([x, y, -1]) cylinder(d = 3.3, h = T + 2);
    }
}

panel();
