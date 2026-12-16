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
- Parts printable on a typical hobby printer (bed ≥ 180 × 180 mm), PLA or PETG.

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
- **Supported pill range (my call):** 5–25 mm long, 2.5–10 mm thick. The body
  (servo mounts, disc diameter, tube spacing, exit holes, funnel) is built once
  for the largest size in that range, so any pill inside it only needs a new
  tube and disc.
- **Tube (my call: pill-shaped, not round):** the inside is the pill's outline
  + 1 mm (length + 1 by width + 1), so pills stack flat and can't spin out of
  line with the pocket or sit two side by side. About 120 mm tall. The shear
  plate is built into the bottom of the tube, so a medicine swap is one tube +
  one disc.
- **Disc pocket:** pill outline + 0.5 mm clearance; depth = pill thickness
  + 0.3 mm, always less than 2× thickness, so only one pill fits.
- **Shear plate:** part of the tube's bottom, with a sharp edge that holds
  back the next pill as the pocket moves away.
- **Before real STL files:** the user supplies width/length/thickness for each
  of the 4 pills. Until then, example files use a common 10 × 10 × 4 mm tablet.
- **Motion:** servo at 0° = fill, 180° = drop. On press: small wiggle at fill
  to settle the pill, turn to drop, wait ~400 ms, return to fill.
- **Exit:** each drop hole feeds one shared funnel into a removable cup.
- **Electronics:** Arduino Nano, one MG90S metal-gear servo and one
  momentary push button per tube, 5 V USB supply feeding the servos directly
  (not through the Nano), 1000 µF capacitor across servo power.
- **Firmware:** debounced buttons; presses ignored while any servo is
  moving; 1 s lockout after each dispense; one servo moves at a time.
- **Sizing:** one settings file holds width/length/thickness per tube;
  the 3D models are generated from it (OpenSCAD).

## Deliverables
1. OpenSCAD models generated from pill measurements (body, tubes, discs,
   shear plates, funnel, cup, button panel) with exported STL files.
2. Parts list with approximate prices.
3. Arduino firmware.
4. Wiring diagram and step-by-step assembly guide, including how to measure
   a pill and how to swap a disc.

## Left to the builder
- Exact case dimensions and layout of the button panel.
- Pin assignments.
- Fastener choice (screws vs. snap fits).
- Servo trim values (firmware provides a calibration mode).
