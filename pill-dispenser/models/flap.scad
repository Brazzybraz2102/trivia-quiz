// Soft flap for soft-gel tubes. Print in TPU, or cut the same shape from
// 1 mm silicone sheet. It slides into the slot at the bottom of the tube and
// lightly touches the disc, wiping back extra pills without pinching them.
include <common.scad>
include <generated/settings.scad>
i = 1;

module flap(i) {
    r = TUBES[i - 1];
    cube([t_w(r) + 2.8, 14 + EDGE_GAP, 1.2]);   // printed lying flat
}

flap(i);
