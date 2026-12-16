# Pill Dispenser — Design

## Intent
A home pill dispenser for personal use. Each medicine sits in its own tube.
Pressing that tube's button drops exactly one pill into a cup. The owner
doesn't want to share which medicines they take, so the design must fit any
pill from simple measurements.

## Goals
- One tube per medicine; 4 tubes in the first build (the design supports 1–6).
- One button per tube; one press = one pill.
- Fits a medicine from three measurements: width, length, thickness (mm).
- Changing a medicine means reprinting only that tube's disc and tube.
- Cheap and buildable at home: 3D printer, basic soldering, about $40–60 in parts.

## Non-goals
- No schedule, reminders, clock, screen, dose log or app.
- No pill-counting sensor (the user sees the pill land in the cup).
- No lock.

## Anti-goals (failure even if it "works")
- Dispensing two pills on one press.
- Crushing or chipping pills.
- Jams the user can't clear by hand.

## Constraints
- Powered from a USB wall charger (5 V, at least 3 A).
- Parts printable on a typical hobby printer (bed ≥ 180 × 180 mm), PLA or PETG. The soft-gel flap needs TPU; if the user's printer can't print
  TPU, a cut piece of thin silicone sheet works instead.

## Approaches considered
1. **Turning disc — chosen.** A disc under each tube has one pill-shaped pocket.
   A servo turns it from "fill" (under the tube) to "drop" (over an exit hole)
   and back. Reliably gives exactly one pill, works with most tablets and
   capsules, and seldom jams. It needs a disc sized to each pill.
2. Sliding plate. Simpler to print and slightly better for long capsules, but
   jams more often with crumbly or sticky pills.
3. Shaking feeder or screw. Handles mixed shapes, but bulky, loud and too
   complicated for a small home machine. Rejected.

The user picked the turning disc.

## How it works (decided)
- **Supported pill range (my call):** 3–30 mm long, 2–12 mm thick. The body
  (servo mounts, disc diameter, tube spacing, exit holes, funnel) is built once
  for the largest size in that range, so any pill inside it only needs a new
  tube and disc.
- **Tube styles:** the user has pills of different shapes, so each tube is one
  of five styles. Every style has a tube, a disc pocket and a hold-back edge
  matched to the pill. A medicine swap is always one tube + one disc.

  | Style | For | Tube inside | Disc pocket | Hold-back edge | Measurements |
  |---|---|---|---|---|---|
  | Round | round tablets, flat or domed | circle, diameter + 1 mm | round, diameter + 0.5 mm | sharp printed edge | diameter, thickness |
  | Oblong | ovals, caplets, hard capsules | pill-shaped (length + 1 by width + 1) so pills can't turn | pill-shaped + 0.5 mm | sharp printed edge | length, width, thickness |
  | Soft gel | soft gels, squishy or slippery pills | pill-shaped, + 1.5 mm | pill-shaped + 0.8 mm, depth 1.1 × thickness | soft flexible flap (printed in TPU) that bends instead of pinching | length, width, thickness |
  | Odd shape | hearts, triangles, other shapes about as wide as long | circle, longest size + 1 mm | round, longest size + 0.8 mm | sharp printed edge | longest size, thickness |
  | Mini | pills under 5 mm | narrow round tube | shallow pocket in a thicker disc with a raised floor, so the disc stays strong | sharp printed edge | diameter, thickness |

  Rules every style keeps:
  - Pocket depth is always less than 2 × pill thickness, so only one pill fits.
  - No pocket can fit two pills side by side. Odd-shape style is only allowed
    when the pill's shortest width is more than half its longest size; the
    generator refuses otherwise and points to the oblong style.
  - Odd shapes whose outline matters (e.g. a long irregular pill) can instead
    use a traced outline: the user traces the pill on paper, and the outline
    sets the tube and pocket shape. This is a later add-on, not in the first build.
- **Per-style motion:** the firmware keeps a motion setting per tube. Soft gels
  and mini pills turn slower, and mini pills get a longer wiggle at fill to
  settle them into the shallow pocket.
- **Motion:** servo at 0° = fill, 180° = drop. On press: small wiggle at fill
  to settle the pill, turn to drop, wait ~400 ms, return to fill.
- **Exit:** each drop hole feeds one shared funnel into a removable cup.
- **Electronics:** Arduino Nano, one MG90S metal-gear servo and one
  momentary push button per tube, 5 V USB supply feeding the servos directly
  (not through the Nano), 1000 µF capacitor across servo power.
- **Firmware:** debounced buttons; presses ignored while any servo is
  moving; 1 s lockout after each dispense; one servo moves at a time.
- **Sizing:** one settings file holds, per tube, its style and measurements;
  the 3D models are generated from it (OpenSCAD).

## Deliverables
1. OpenSCAD models: body, funnel, cup and button panel, plus a tube + disc
   generator for each of the five styles, driven by one settings file. Example
   STL files for each style.
2. Parts list with approximate prices.
3. Arduino firmware.
4. Wiring diagram and step-by-step assembly guide, including how to measure
   a pill and how to swap a disc.

## Left to the builder
- Exact case dimensions and layout of the button panel.
- Pin assignments.
- Fastener choice (screws vs. snap fits).
- Servo trim values (firmware provides a calibration mode).
