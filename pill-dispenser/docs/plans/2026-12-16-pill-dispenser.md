# Pill Dispenser Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build files for a home pill dispenser. It has one button per tube and drops exactly one pill per press. There are five tube styles, sized from the user's pill measurements.

**Architecture:** A Python sizing tool reads `config.toml`, which holds each tube's style and pill measurements. It checks every pill against the one-pill rules and writes two files: an OpenSCAD settings file and a firmware header. OpenSCAD models use the settings file to make the tubes, discs, body, funnel, cup and button panel as STL files. The Arduino firmware keeps all decisions in a plain C++ dispenser module that is tested on the computer. A thin `.ino` sketch connects that module to the pins and servos.

**Tech Stack:** Python 3.11+ (`tomllib`, `dataclasses`, pytest), OpenSCAD 2021+ CLI, Arduino C++ (Nano, `Servo.h`, `EEPROM.h`), g++ for host tests, arduino-cli for compile checks.

**Spec:** `pill-dispenser/docs/2026-12-16-pill-dispenser-design.md`

## Global Constraints

- Everything lives under `pill-dispenser/`. Nothing outside that folder changes.
- Tubes: 1–6 in the config; the example config has 4.
- Pill range: length 3–30 mm, thickness 2–12 mm.
- Styles: `round`, `oblong`, `softgel`, `odd`, `mini`. Spelled exactly like this in the config, Python and firmware.
- Pocket depth must be less than 2 × pill thickness. No pocket dimension may be at least 2 × the pill's matching smallest dimension, so two pills can never fit side by side.
- `odd` is allowed only when width > 0.5 × length. Otherwise the tool refuses and names `oblong`.
- `mini` is required when the longest size is under 5 mm, and allowed only then.
- Servo positions: 0° = fill, 180° = drop. The firmware holds at drop for 400 ms, then a 1000 ms lockout follows. One servo moves at a time. Presses are ignored while any servo is moving.
- Power: 5 V USB supply, at least 3 A, wired to the servos directly. Add a 1000 µF capacitor across servo power.
- Printable on a 180 × 180 mm bed in PLA or PETG. The soft-gel flap is TPU, or cut from silicone sheet.
- Example STL files use a 10 × 10 × 4 mm tablet until the user supplies real measurements.

## Review Focus

1. **A held or bounced button** must give one pill per press, not repeat while held. Tested in Task 4 (`held_button_dispenses_once`).
2. **Two buttons pressed together** must give exactly one pill, from the first button. The second press is ignored. Tested in Task 4 (`simultaneous_press_ignored`).
3. **Power-up must never dispense.** Servos attach at fill, and no button counts as pressed at boot, even if one is held. Tested in Task 4 (`boot_with_button_held_does_nothing`).
4. **Measurements typed in the wrong unit** (0.8 meaning cm) or as zero or negative must be refused with a message giving the allowed range. Tested in Task 1 (`test_rejects_out_of_range`).
5. **A bad config** (0 or 7 tubes, unknown style, missing field) must fail with a message that names the tube number and the field. Tested in Task 2 (`test_config_errors_name_tube_and_field`).

## File Structure

```
pill-dispenser/
  config.toml                      # user edits: per-tube style + measurements
  sizing/__init__.py
  sizing/pills.py                  # PillSpec, Geometry, compute_geometry, SizingError
  sizing/build.py                  # load config, write settings.scad + tube_config.h, run openscad
  tests/test_pills.py
  tests/test_build.py
  tests/test_models.py
  models/common.scad               # fixed body constants (sized for the max range)
  models/tube.scad                 # tube(i) per style, includes hold-back edge/flap slot
  models/disc.scad                 # disc(i) per style
  models/flap.scad                 # soft-gel TPU flap
  models/body.scad  models/funnel.scad  models/cup.scad  models/panel.scad
  models/generated/settings.scad   # written by build.py
  stl/                             # written by build.py
  firmware/dispenser/dispenser.ino
  firmware/dispenser/dispenser_logic.h / .cpp
  firmware/dispenser/tube_config.h # written by build.py
  firmware/test/test_logic.cpp
  firmware/Makefile                # `make test` builds and runs host tests
  docs/parts-list.md  docs/assembly.md  docs/measuring.md
```

---

### Task 1: Pill sizing and one-pill rules

**Files:**
- Create: `pill-dispenser/sizing/__init__.py`, `pill-dispenser/sizing/pills.py`
- Test: `pill-dispenser/tests/test_pills.py`

**Interfaces:**
- Produces:
  - `STYLES = ("round", "oblong", "softgel", "odd", "mini")`
  - `@dataclass(frozen=True) PillSpec(style: str, length: float, width: float, thickness: float)`. For `round` and `mini`, length is the diameter and width equals length. For `odd`, length is the longest size and width the shortest.
  - `@dataclass(frozen=True) Geometry(tube_shape: str, tube_l: float, tube_w: float, pocket_shape: str, pocket_l: float, pocket_w: float, pocket_depth: float, disc_thickness: float, edge: str, speed: str)`, where `tube_shape`/`pocket_shape` ∈ {"circle", "stadium"}, `edge` ∈ {"sharp", "flap"}, `speed` ∈ {"normal", "slow", "mini"}
  - `class SizingError(ValueError)`
  - `compute_geometry(spec: PillSpec) -> Geometry` (validates first)

Values (mm):

| style | tube | pocket | depth | disc_thickness | edge | speed |
|---|---|---|---|---|---|---|
| round | circle, L+1 | circle, L+0.5 | T+0.3 | max(4, depth+2) | sharp | normal |
| oblong | stadium, (L+1)×(W+1) | stadium, (L+0.5)×(W+0.5) | T+0.3 | max(4, depth+2) | sharp | normal |
| softgel | stadium, (L+1.5)×(W+1.5) | stadium, (L+0.8)×(W+0.8) | 1.1×T | max(4, depth+2) | flap | slow |
| odd | circle, L+1 | circle, L+0.8 | T+0.3 | max(4, depth+2) | sharp | normal |
| mini | circle, L+0.8 | circle, L+0.4 | T+0.3 | max(5, depth+3) (raised floor) | sharp | mini |

- [ ] **Step 1: Write the failing tests**

```python
def test_round_geometry():
    g = compute_geometry(PillSpec("round", 10, 10, 4))
    assert (g.tube_shape, g.tube_l, g.pocket_l) == ("circle", 11, 10.5)
    assert g.pocket_depth == pytest.approx(4.3) and g.disc_thickness == pytest.approx(6.3)
    assert (g.edge, g.speed) == ("sharp", "normal")

def test_oblong_geometry():
    g = compute_geometry(PillSpec("oblong", 20, 8, 6))
    assert (g.tube_shape, g.tube_l, g.tube_w) == ("stadium", 21, 9)
    assert (g.pocket_l, g.pocket_w) == (20.5, 8.5)

def test_softgel_uses_flap_and_slow():
    g = compute_geometry(PillSpec("softgel", 20, 9, 8))
    assert (g.edge, g.speed, g.pocket_depth) == ("flap", "slow", pytest.approx(8.8))

def test_mini_has_raised_floor():
    g = compute_geometry(PillSpec("mini", 4, 4, 2))
    assert g.disc_thickness == pytest.approx(5.3) and g.speed == "mini"

@pytest.mark.parametrize("spec", [PillSpec(s, 10, 10, 4) for s in ("round", "oblong", "softgel", "odd")]
                                 + [PillSpec("mini", 4, 4, 2), PillSpec("oblong", 30, 6, 2)])
def test_one_pill_rules_hold(spec):
    g = compute_geometry(spec)
    assert g.pocket_depth < 2 * spec.thickness
    assert g.pocket_w < 2 * spec.width and g.pocket_l < 2 * spec.length

def test_odd_refuses_long_pill_and_names_oblong():
    with pytest.raises(SizingError, match="oblong"):
        compute_geometry(PillSpec("odd", 20, 8, 5))

def test_small_pill_requires_mini():
    with pytest.raises(SizingError, match="mini"):
        compute_geometry(PillSpec("round", 4, 4, 2))
    with pytest.raises(SizingError, match="under 5"):
        compute_geometry(PillSpec("mini", 6, 6, 3))

@pytest.mark.parametrize("l,w,t", [(0.8, 0.8, 0.4), (0, 5, 3), (-5, 5, 3), (31, 8, 5), (10, 10, 13)])
def test_rejects_out_of_range(l, w, t):
    with pytest.raises(SizingError, match="3–30"):  # message states both ranges
        compute_geometry(PillSpec("round" if l == w else "oblong", l, w, t))

def test_unknown_style():
    with pytest.raises(SizingError, match="round, oblong, softgel, odd, mini"):
        compute_geometry(PillSpec("capsule", 10, 5, 5))

def test_round_width_must_equal_length():
    with pytest.raises(SizingError):
        compute_geometry(PillSpec("round", 10, 8, 4))
```

The range error message must include "length 3–30 mm" and "thickness 2–12 mm".

- [ ] **Step 2: Run the tests and check that they fail.** Run: `cd pill-dispenser && python3 -m pytest tests/test_pills.py -q`. Expected: import error.
- [ ] **Step 3: Implement `pills.py`.** Validate in this order: style, then range, then the style/size rules. Compute from the table. Finally, check the one-pill rules, raising `SizingError` if any is broken. For `odd`, that message also names `oblong`, since a pill just over the width limit can still fail this check.
- [ ] **Step 4: Run the tests and check that they pass.** Same command. Expected: all pass.
- [ ] **Step 5: Commit.** Run `git add pill-dispenser/sizing pill-dispenser/tests/test_pills.py && git commit -m "pill-dispenser: sizing rules per tube style"`

---

### Task 2: Config loading and generated settings

**Files:**
- Create: `pill-dispenser/config.toml`, `pill-dispenser/sizing/build.py`
- Test: `pill-dispenser/tests/test_build.py`

**Interfaces:**
- Consumes: `PillSpec`, `compute_geometry`, `SizingError` from Task 1.
- Produces:
  - `load_config(path: Path) -> list[PillSpec]`
  - `write_scad_settings(geoms: list[Geometry], path: Path) -> None`. This writes `TUBE_COUNT = n;` and `TUBES = [[tube_shape, tube_l, tube_w, pocket_shape, pocket_l, pocket_w, pocket_depth, disc_thickness, edge], ...];`, with strings quoted. The models use these variable names.
  - `write_firmware_header(geoms: list[Geometry], path: Path) -> None`. This writes `#define TUBE_COUNT n` and `static const uint8_t TUBE_SPEED[TUBE_COUNT] = {SPEED_NORMAL, ...};`, using the `Speed` enum from Task 4.
  - CLI: `python3 -m sizing.build [--config config.toml] [--no-stl]`. It writes `models/generated/settings.scad` and `firmware/dispenser/tube_config.h`, then STL files unless `--no-stl` (Task 3). On a `SizingError` it exits with code 1 and prints `Tube N: <message>`.

Config format (the example file holds 4 tubes, each `round` 10/10/4, with comments explaining each style and field):

```toml
[[tube]]
style = "round"   # round | oblong | softgel | odd | mini
length = 10.0     # mm (diameter for round/mini, longest size for odd)
width = 10.0      # mm (same as length for round/mini, shortest size for odd)
thickness = 4.0   # mm
```

- [ ] **Step 1: Write the failing tests.**
  - `test_example_config_loads`: the example config gives 4 specs, all `round` 10/10/4.
  - `test_scad_settings_written`: the output has `TUBE_COUNT = 4;` and contains `["circle", 11, 11, "circle", 10.5, 10.5, 4.3, 6.3, "sharp"]`. Format numbers with `:g`.
  - `test_firmware_header_written`: the output has `#define TUBE_COUNT 4` and `SPEED_NORMAL`.
  - `test_config_errors_name_tube_and_field`, parametrized over these cases: no tubes (message "1–6 tubes"), 7 tubes ("1–6 tubes"), tube 2 missing `thickness` ("Tube 2" and "thickness"), and tube 3 with style "capsule" ("Tube 3").
  - `test_cli_exit_code_on_bad_pill`: `main(["--config", bad, "--no-stl"])` returns 1, and the message printed on stderr starts with "Tube 1:".
- [ ] **Step 2: Run the tests and check that they fail.** Run: `python3 -m pytest tests/test_build.py -q`.
- [ ] **Step 3: Implement `build.py`** with `main(argv: list[str] | None = None) -> int`. Missing fields become `SizingError` naming the tube and the field.
- [ ] **Step 4: Run the tests and check that they pass.** Then run `python3 -m sizing.build --no-stl` and confirm that both generated files exist.
- [ ] **Step 5: Commit** the config, `build.py`, the tests and the generated files.

---

### Task 3: 3D models and STL export

**Files:**
- Create: `pill-dispenser/models/*.scad` (as listed in File Structure), `pill-dispenser/stl/`
- Modify: `pill-dispenser/sizing/build.py` (add `export_stls(out_dir: Path) -> list[Path]`)
- Test: `pill-dispenser/tests/test_models.py`

**Interfaces:**
- Consumes: `TUBE_COUNT` and `TUBES` from `models/generated/settings.scad`.
- Produces: `tube(i)`, `disc(i)`, `flap(i)`, `body()`, `funnel()`, `cup()`, `panel()` modules. Each top-level file renders its part when opened. Per-tube files take `-D i=N`. STL names: `tube_N.stl`, `disc_N.stl`, `flap_N.stl` (soft-gel tubes only), `body.stl`, `funnel.stl`, `cup.stl`, `panel.stl`.

Fixed values in `common.scad` (the body is sized for the largest pill once):
- Disc diameter 84 mm. The pocket's centre sits 24 mm from the disc's centre, so a 31.5 mm pocket still sits inside the rim.
- Disc ↔ servo: an MG90S horn socket in the disc's centre.
- Tube wall 2 mm, tube height 120 mm. Every tube has the same outer socket (a 36 mm circle), so any style fits any slot in the body.
- The hold-back edge is the bottom face of the tube, 0.3 mm above the disc, with a 45° chamfer facing the direction the disc turns. A `flap` tube has a 1.5 mm slot there for the TPU or silicone flap instead.
- Drop hole: 34 mm diameter, at 180° from the fill position.
- The body is built from one-slot modules, each 88 mm wide, that bolt together side by side. `TUBE_COUNT` sets how many modules to print. The funnel splits the same way. Each part must fit a 180 × 180 mm bed.

Install tools first: `apt-get install -y openscad`. If that fails, download the OpenSCAD AppImage from its GitHub releases and use `--appimage-extract`.

- [ ] **Step 1: Write the failing tests.**
  - `test_every_style_renders`: for each style, write a one-tube config with a valid pill (round 10/10/4, oblong 20/8/6, softgel 20/9/8, odd 12/10/5, mini 4/4/2), run `export_stls`, and assert each expected STL exists, is not empty and starts with `solid`. Export with `--export-format asciistl`.
  - `test_flap_only_for_softgel`: `flap_1.stl` exists for softgel and for no other style.
  - `test_parts_fit_bed`: parse each STL's vertices; every part's X and Y extent is ≤ 180 mm.
  - `test_pocket_matches_geometry`: render `disc_1` for round 10/10/4. The STL's Z extent equals `disc_thickness`, within 0.05 mm.
  - If `openscad` isn't installed, the tests fail with a message saying how to install it. They don't skip.
- [ ] **Step 2: Run the tests and check that they fail.** Run: `python3 -m pytest tests/test_models.py -q`.
- [ ] **Step 3: Implement the `.scad` modules and `export_stls`.** Run `openscad -o <out> -D i=N <file>`, using the `common.scad` values above.
- [ ] **Step 4: Run the tests and check that they pass.** Then run `python3 -m sizing.build` with the example config, which should produce the example STL files. Render one tube and disc to PNG (`openscad --render -o x.png`) and look at them to check they're the right shape.
- [ ] **Step 5: Commit** the models, the changes to `build.py`, the tests and the example STL files.

---

### Task 4: Dispenser logic (host-tested)

**Files:**
- Create: `pill-dispenser/firmware/dispenser/dispenser_logic.h`, `dispenser_logic.cpp`, `pill-dispenser/firmware/test/test_logic.cpp`, `pill-dispenser/firmware/Makefile`

**Interfaces:**
- Produces (plain C++11, no Arduino headers):
  - `enum Speed : uint8_t { SPEED_NORMAL, SPEED_SLOW, SPEED_MINI };`
  - `struct Profile { uint8_t degPerStep; uint16_t stepMs; uint8_t wiggles; uint8_t wiggleDeg; };`
    Values: NORMAL {6, 10, 1, 10}, SLOW {3, 15, 1, 8}, MINI {3, 15, 3, 8}.
  - `class Dispenser { public: Dispenser(uint8_t tubeCount, const uint8_t* speeds); void begin(const bool* buttonsDown, uint32_t nowMs); void update(const bool* buttonsDown, uint32_t nowMs); int8_t activeTube() const; uint8_t angle(uint8_t tube) const; uint16_t dispensedCount(uint8_t tube) const; };`
  - Behaviour: 30 ms debounce. A press is counted on the release→press edge only. Any button held at `begin` must be released before it counts. A dispense runs: wiggle at fill (`wiggles` × ±`wiggleDeg`), step to 180°, hold 400 ms, step back to 0°. `dispensedCount` goes up once the disc reaches drop. Then comes a 1000 ms lockout, during which all presses are ignored. While a tube is busy, presses on any tube are ignored, not queued. `angle()` is 0 for every tube at `begin`.

- [ ] **Step 1: Write the failing tests** in `test_logic.cpp`. Use a small `CHECK(cond)` macro and drive the code with a simulated clock in 1 ms steps:
  - `press_dispenses_one`: one press of tube 0 → angle reaches 180, then returns to 0; `dispensedCount(0) == 1`.
  - `held_button_dispenses_once`: hold for 5000 ms → count 1.
  - `bounce_ignored`: toggle 5 times within 20 ms, then hold → count 1.
  - `simultaneous_press_ignored`: press 0 and 1 in the same ms → tube 0 active, `dispensedCount(1) == 0` after everything finishes.
  - `press_during_lockout_ignored`: a second press 500 ms after return → count stays 1. A press 1100 ms after return → count 2.
  - `boot_with_button_held_does_nothing`: `begin` with button 0 down, hold 3000 ms → count 0. Release, then press → count 1.
  - `slow_profile_takes_longer`: the time from press to return is longer for SPEED_SLOW than for SPEED_NORMAL, and SPEED_MINI wiggles 3 times (count the direction changes near 0°).
- [ ] **Step 2: Run the tests and check that they fail.** Run: `make -C pill-dispenser/firmware test` (`g++ -std=c++11 -Wall -Werror -Idispenser`).
- [ ] **Step 3: Implement `dispenser_logic.cpp`** as a state machine per active tube: IDLE → WIGGLE → TO_DROP → HOLD → TO_FILL → LOCKOUT → IDLE.
- [ ] **Step 4: Run the tests and check that they pass.** Expected: `all tests passed`, exit code 0.
- [ ] **Step 5: Commit.**

---

### Task 5: Arduino sketch and calibration

**Files:**
- Create: `pill-dispenser/firmware/dispenser/dispenser.ino`

**Interfaces:**
- Consumes: `Dispenser` and `Speed` (Task 4), `TUBE_COUNT` and `TUBE_SPEED` (`tube_config.h`, Task 2).
- Pins: buttons D2, D3, D4, D5, D7, D8 (`INPUT_PULLUP`, pressed = LOW). Servos D6, D9, D10, D11, A0, A1. Only the first `TUBE_COUNT` are used.
- Trim: for each tube, a `fillUs` and a `dropUs` pulse width. The defaults are 600 and 2400. They're stored in EEPROM with a magic byte `0xD1`, and the logic angle is mapped linearly onto them.
- Calibration: hold button 1 during power-up to enter calibration mode (115200 baud). Commands: `t <tube> fill <us>`, `t <tube> drop <us>`, `move <tube> fill|drop`, `save`, `exit`. Out-of-range values (outside 500–2500) are refused with an error line.
- Servos attach and are written to the fill position before the main loop starts. Only the active tube's servo gets pulses.

- [ ] **Step 1: Install arduino-cli** (`curl` the release from github.com/arduino/arduino-cli). Then run `arduino-cli core install arduino:avr` and `arduino-cli lib install Servo`.
- [ ] **Step 2: Write the sketch.**
- [ ] **Step 3: Compile.** Run: `arduino-cli compile --fqbn arduino:avr:nano pill-dispenser/firmware/dispenser`. Expected: success, and flash use under 90 %.
- [ ] **Step 4: Re-run the host tests** (`make -C pill-dispenser/firmware test`) to confirm the shared files still pass.
- [ ] **Step 5: Commit.**

---

### Task 6: Parts list, wiring and guides

**Files:**
- Create: `pill-dispenser/docs/parts-list.md`, `pill-dispenser/docs/assembly.md`, `pill-dispenser/docs/measuring.md`, `pill-dispenser/README.md`

Content each must have:
- **parts-list.md:** the Nano, MG90S servos ×4, 12 mm momentary buttons ×4, a 5 V 3 A USB supply with a USB breakout, the 1000 µF capacitor, wires, M3 screws, filament (PLA/PETG, plus TPU or 0.5 mm silicone sheet for soft gels). Each with a rough price and a total in the $40–60 range.
- **assembly.md:** a wiring table matching Task 5's pins, and a text wiring diagram. Servo power goes straight from the supply, not through the Nano, with a shared ground. Then print settings, step-by-step assembly, the calibration steps, and how to swap a medicine (edit the config, run the build, print one tube and one disc).
- **measuring.md:** how to measure length, width and thickness with calipers, measuring 3 pills and using the largest. How to choose a style, using the table from the spec. What the sizing errors mean.
- **README.md:** a short overview and links, plus a safety note. This is a homemade device: check each tube after refilling, and check that the pill in the cup is the right one.

- [ ] **Step 1: Write the docs.**
- [ ] **Step 2: Check them.** Every pin in `assembly.md` matches `dispenser.ino` (check with grep). Every command in the docs runs as written (`python3 -m sizing.build --no-stl`, `make -C firmware test`).
- [ ] **Step 3: Commit and push the branch.**
