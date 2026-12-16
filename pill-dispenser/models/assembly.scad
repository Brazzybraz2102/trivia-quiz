// Parts placed where they sit in the machine, for clearance checks
// (tests/test_models.py) and for looking at the whole slot in OpenSCAD.
// Origin = servo shaft; z = 0 is where the floor's underside would be +4.
include <common.scad>
use <body.scad>
use <disc.scad>
use <tube.scad>
use <funnel.scad>

module body_part() { body(); }

// 0.05 mm running gap: the disc slides on the floor without touching in the model
module placed_disc(r) { translate([0, 0, FLOOR_TOP + 0.05]) disc_row(r); }

module placed_tube(r) {
    translate([0, POCKET_R, FLOOR_TOP + 0.05 + p_depth(r) + EDGE_GAP]) tube_row(r);
}

module placed_funnel() {
    translate([0, -POCKET_R, FLOOR_BOTTOM - FUNNEL_H]) funnel();
}

// Typical MG90S: case, mounting tabs and the round gear boss on top.
module servo_envelope() {
    cx = SERVO_SHAFT_OFFSET;
    translate([cx - SERVO_L / 2 + 0.2, -SERVO_W / 2 + 0.2, SERVO_TAB_TOP - SERVO_TAB_T - SERVO_BELOW_TABS])
        cube([SERVO_L - 0.4, SERVO_W - 0.4, SERVO_BELOW_TABS + SERVO_TAB_T + SERVO_ABOVE_TABS]);
    translate([cx - SERVO_TAB_SPAN / 2 + 0.2, -SERVO_W / 2 + 0.2, SERVO_TAB_TOP - SERVO_TAB_T])
        cube([SERVO_TAB_SPAN - 0.4, SERVO_W - 0.4, SERVO_TAB_T]);
    translate([0, 0, SERVO_TAB_TOP + SERVO_ABOVE_TABS]) cylinder(r = SERVO_BOSS_R - 0.2, h = SERVO_BOSS_H);
}

// A thin slab just under the floor top, covering everywhere the pocket
// passes in a full turn (either direction), except over the drop hole.
module pocket_path_floor(r) {
    inner = POCKET_R - p_w(r) / 2;
    outer = sqrt(pow(POCKET_R + p_w(r) / 2, 2) + pow(p_l(r) / 2, 2));
    translate([0, 0, FLOOR_TOP - 0.6]) difference() {
        cylinder(r = outer, h = 0.5);
        translate([0, 0, -1]) cylinder(r = inner, h = 3);
        translate([0, -POCKET_R, -1]) cylinder(r = DROP_HOLE_R + 0.01, h = 3);
    }
}

// Whole slot for viewing: openscad assembly.scad
if (is_undef(CHECK)) {
    body_part();
    placed_disc(TUBES[0]);
    placed_tube(TUBES[0]);
    placed_funnel();
    %servo_envelope();
}
