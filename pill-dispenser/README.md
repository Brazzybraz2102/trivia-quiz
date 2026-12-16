# Pill dispenser

A home-built pill dispenser. Each medicine has its own tube. Press that tube's
button and exactly one pill drops into the tray.

- **Tube styles** for different pills: `round`, `oblong`, `softgel`, `odd`, `mini`
- **Sized from your measurements:** enter each pill's size in `config.toml`,
  run one command, and print the tube and disc for it
- **Arduino Nano** program with debounce, one tube at a time, and a lockout
  so a held or double-pressed button never gives extra pills

## Start here

1. [Measure your pills and pick a style](docs/measuring.md)
2. [Buy the parts](docs/parts-list.md) (about $40–60)
3. [Make the files, print, wire, assemble and calibrate](docs/assembly.md)

## Make the 3D files

```bash
pip install pytest            # only needed to run the tests
sudo apt-get install -y openscad
python3 -m sizing.build       # reads config.toml, writes stl/ and the firmware settings
```

## Folder map

| Folder | What's in it |
|---|---|
| `config.toml` | Your tubes: style and pill measurements |
| `sizing/` | Checks measurements and makes the files |
| `models/` | OpenSCAD models (open them in OpenSCAD to look around) |
| `stl/` | Files to print (examples are for a 10 × 10 × 4 mm tablet) |
| `firmware/dispenser/` | Arduino program; open `dispenser.ino` in the Arduino IDE |
| `docs/` | Guides, design and build plan |

## Tests

```bash
python3 -m pytest tests -q
make -C firmware test
```

## Safety

This is a homemade device and it can make mistakes. After refilling a tube,
check that the right medicine is in the right tube. Check each pill in the
tray before you take it. Keep the machine away from children and pets; it
has no lock.
