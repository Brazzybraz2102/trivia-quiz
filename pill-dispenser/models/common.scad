// Fixed sizes shared by every part (mm). The body is sized once for the
// largest pill (30 mm long, 12 mm thick), so any tube style fits any slot.
//
// Layout of one slot, seen from above (origin = servo shaft):
//   fill position  (0, +POCKET_R)  – under the tube, at the back
//   drop position  (0, -POCKET_R)  – over the drop hole, at the front
// The disc turns 180° counter-clockwise from fill to drop.

$fn = 64;

POCKET_R     = 25;    // disc centre -> pocket centre
PLATE_R      = 43.5;  // thin part of the disc (pocket goes through it)
DISC_R       = 46.5;  // outer edge of the stiffening rim
HUB_R        = 6.5;   // raised hub that holds the servo horn

FLOOR_TOP    = 8;     // the disc slides on this surface
FLOOR_BOTTOM = -4;
WELL_R       = 48.5;  // inside of the wall around the disc
WELL_TOP     = 26;
COLLAR_Z     = 26;    // above the thickest disc (8 + 13.2 + 2 = 23.2); flange rests at z = 30
COLLAR_T     = 4;
SOCKET_R     = 18;    // every tube has this outer radius at the bottom
FLANGE_R     = 22;
TUBE_TOP     = 130;   // top of the tube, measured from the floor's underside
EDGE_GAP     = 0.3;   // gap between tube bottom and disc top
DROP_HOLE_R  = 17;

MODULE_W     = 100;   // slot modules bolt together side by side (x)
MODULE_D     = 110;   // front to back (y)
LEG_H        = 60;    // legs below the floor: room for funnel + tray

// MG90S servo (check against your servo; these are typical sizes)
SERVO_L      = 23.2;
SERVO_W      = 12.6;
SERVO_SHAFT_OFFSET = 6;    // shaft sits this far from the body's centre
SERVO_HOLE_SPACING = 27.6; // between the two mounting-tab screw holes
HORN_SLOT    = [21, 6, 2.5]; // two-arm horn recess under the hub

BUTTON_HOLE_D = 12.2;
BUTTON_PITCH  = 24;

// Tube settings row fields (from generated/settings.scad)
function t_shape(r)   = r[0];
function t_l(r)       = r[1];
function t_w(r)       = r[2];
function p_shape(r)   = r[3];
function p_l(r)       = r[4];
function p_w(r)       = r[5];
function p_depth(r)   = r[6];
function d_thick(r)   = r[7];
function edge(r)      = r[8];

// A circle or a stadium (rounded slot) with its long side along x.
module outline(shape, l, w) {
    if (shape == "circle") circle(d = l);
    else hull() {
        translate([-(l - w) / 2, 0]) circle(d = w);
        translate([ (l - w) / 2, 0]) circle(d = w);
    }
}

// Typical MG90S heights (check against yours). The tabs screw up into the
// underside of the floor; only the gear boss pokes up, under the disc hub.
SERVO_TAB_SPAN   = 32.5;
SERVO_TAB_T      = 2.5;
SERVO_ABOVE_TABS = 4.5;   // case top above the tabs
SERVO_BELOW_TABS = 16;
SERVO_BOSS_R     = 6;
SERVO_BOSS_H     = 4;
// Case top sits under a solid floor; only the boss pokes up, through a
// small hole, ending just under the disc.
SERVO_CASE_TOP   = FLOOR_TOP - SERVO_BOSS_H - 0.5;
SERVO_TAB_TOP    = SERVO_CASE_TOP - SERVO_ABOVE_TABS;
SERVO_BOSS_HOLE_R = SERVO_BOSS_R + 1;
FUNNEL_SCREW_ANGLES = [200, 270, 340];   // all on the front side, clear of the servo
FUNNEL_CLIP_Y    = -7.5;   // funnel stays in front of this (servo side)
FUNNEL_H         = 30;
