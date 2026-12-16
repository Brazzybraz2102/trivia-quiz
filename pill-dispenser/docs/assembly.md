# Building the dispenser

## 1. Make the files

1. Measure your pills and edit `config.toml` ([measuring guide](measuring.md)).
2. Run `python3 -m sizing.build`. It checks every pill, then writes:
   - `stl/` – the files to print
   - `firmware/dispenser/tube_config.h` – tube settings for the Arduino program

## 2. Print

PLA or PETG, 0.2 mm layers, 3 walls, 20 % infill, unless noted.

| File | How many | Notes |
|---|---|---|
| `body.stl` | 1 per tube | Print upright (as exported); supports under the collar |
| `funnel.stl` | 1 per tube | Print with the wide end down |
| `tray.stl` | 1 per tube | |
| `panel.stl` | 1 | |
| `tube_N.stl` | 1 each | Print standing on its bottom; no supports |
| `disc_N.stl` | 1 each | Print flat; 100 % infill; **sand the top smooth** |
| `flap_N.stl` | 1 each (soft-gel tubes only) | TPU, or cut the same shape from 1 mm silicone sheet |

After printing a disc, check that one pill drops into its pocket easily and
that two pills can't fit in it at once. If the pill sticks, sand the pocket edge.

## 3. Wiring

| Tube | Button pin | Servo signal pin |
|---|---|---|
| 1 | D2 | D6 |
| 2 | D3 | D9 |
| 3 | D4 | D10 |
| 4 | D5 | D11 |
| 5 | D7 | A0 |
| 6 | D8 | A1 |

```
 USB charger (5 V, 3 A) ──► USB breakout
                              +5V ──┬──────────────► every servo red wire
                                    ├─ 1000 µF (+)
                              GND ──┼─ 1000 µF (−)
                                    ├──────────────► every servo brown/black wire
                                    └──────────────► Nano GND
 Nano 5V pin: NOT connected to the servo supply.
 Nano powered by its own USB cable (or the breakout's +5V into the Nano's 5V
 pin only if you never plug the Nano into a computer at the same time).

 Each button: one leg ──► its Nano pin (D2, D3 ...)
              other leg ──► GND
 Each servo orange/yellow wire ──► its signal pin (D6, D9 ...)
```

The servos must take power straight from the charger, **not** through the
Nano – four servos moving draws more than the Nano can supply. All grounds must
be connected together.

## 4. Assemble

1. Bolt the slots side by side with M3 screws through the side walls.
2. Push each servo up into the pocket under the floor, shaft first, so the
   round gear boss pokes up through the small hole. Screw its tabs up into
   the floor with M2 screws. The floor around the hole stays solid, so pills
   slide over it without catching.
3. Screw a funnel under each drop hole (M2.5).
4. Fit the two-arm horn that came with the servo, and press the disc onto it
   (the horn sits in the slot under the hub). Don't screw it yet – you set
   the exact positions in calibration (step 6), then fit the screw.
5. For soft-gel tubes, slide the flap into the slot at the bottom of the tube.
6. Drop each tube into its collar.
7. Mount the panel at the front, buttons in the same order as the slots
   (left button = left slot = tube 1). Screw the Nano to the panel's back.
8. Slide the trays in under the funnels.

## 5. Load the program

1. Install the Arduino IDE. In **Library Manager** install **Servo**.
2. Open `firmware/dispenser/dispenser.ino`.
3. Board: **Arduino Nano**; Processor: **ATmega328P** (try "Old Bootloader"
   if upload fails). Upload.

## 6. Calibrate (do this before adding pills)

1. Unplug the power. Hold **button 1** and plug the power back in.
2. Open **Tools → Serial Monitor**, set **115200 baud**, line ending **Newline**.
3. For each tube:
   - `t 1 fill 600` – adjust the number until the pocket sits exactly under the tube.
     (Lift the disc off and turn it on the horn if it's far off, then fine-tune here.)
   - `t 1 drop 2400` – adjust until the pocket sits exactly over the drop hole.
   - `move 1 fill` then `move 1 drop` and **watch which way the disc turns**.
     Seen from above, the pocket must go from the back **through the left
     side** to the front (counter-clockwise). Servos differ; if yours goes
     through the right side, swap the two numbers (give `fill` the larger one
     and `drop` the smaller one) and find the positions again.
     This matters most for soft gels: their flap is on the left side of the tube.
4. `save`, then `exit`. Screw each horn screw through its disc's hub.

Calibrating with pills in a tube will drop a pill each time you move it to
`drop` – empty the tube first, or keep the tray in.

Numbers must be between 500 and 2500. Small steps (20–50) are best.

## 7. Test

Fill a tube with 10 pills. Press its button 10 times, waiting between
presses. You should get exactly one pill each time. If you get none:
the pocket may be too tight (sand it) or the fill position is off. If a pill
gets crushed or stuck at the edge: check the drop position, or for soft gels
check the flap.

## Changing a medicine

1. Measure the new pill and change that tube's block in `config.toml`.
2. Run `python3 -m sizing.build`.
3. Re-upload the program (the style can change the speed).
4. Print only that tube's `tube_N.stl` and `disc_N.stl` (plus `flap_N.stl` for soft gels).
5. Swap the disc and tube; re-check calibration for that tube.

## How it behaves

- One press = one pill. Holding the button gives nothing extra.
- While any disc is moving, and for 1 second after, all buttons are ignored.
- Switching on never drops a pill.
