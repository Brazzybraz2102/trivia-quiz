// Pill tray: slides in under the funnels from the front. Print one per tube;
// trays sit end to end under the row of slots.
include <common.scad>

module tray() {
    L = MODULE_W - 10; D = 50; H = 25; WALL = 2;
    difference() {
        translate([-L / 2, -D / 2, 0]) cube([L, D, H]);
        translate([-L / 2 + WALL, -D / 2 + WALL, WALL]) cube([L - 2 * WALL, D - 2 * WALL, H]);
        // finger notch at the front
        translate([0, -D / 2, H]) rotate([90, 0, 0]) cylinder(r = 10, h = 6, center = true);
    }
}

tray();
