# Measuring pills and choosing a style

## What to measure

Use digital calipers (about $10) if you can; a ruler works but is less exact.
Measure **3 pills** of the same medicine and write down the **largest** of
each number, in **millimetres**.

| Measurement | How |
|---|---|
| **Length** | The longest distance across the pill, lying flat |
| **Width** | The distance across the pill at right angles to the length, lying flat |
| **Thickness** | The height of the pill lying flat, at its thickest point (the dome on domed tablets) |

For a round pill, length and width are both the diameter.

## Choosing a style

| Style | Use it for | Enter |
|---|---|---|
| `round` | Round tablets, flat or domed | length = width = diameter |
| `oblong` | Ovals, caplets, hard capsules | length, width |
| `softgel` | Soft gels, squishy or slippery pills | length, width |
| `odd` | Hearts, triangles and other shapes about as wide as long | length = longest size, width = shortest size |
| `mini` | Any pill under 5 mm | length = width = diameter |

Supported sizes: **length 3–30 mm, thickness 2–12 mm.**

## Example `config.toml` entry

```toml
[[tube]]
style = "oblong"
length = 19.5
width = 8.2
thickness = 6.1
```

## What the error messages mean

| Message | What to do |
|---|---|
| `Length … is out of range`, `Thickness … is out of range`, `Width … must be more than 0` | The message names the measurement. Check you measured in millimetres (8 mm, not 0.8 cm). Pills outside length 3–30 mm or thickness 2–12 mm can't be used. |
| `Pills under 5 mm need the 'mini' style` | Change the style to `mini`. |
| `The 'mini' style is only for pills under 5 mm` | Use `round` (or another style) instead. |
| `too long and narrow for 'odd'; use 'oblong'` | The pill's width is half its length or less; `oblong` holds it in line. |
| `Pocket would be wide enough for two pills side by side` | Try `oblong`; for a very irregular pill this machine may not be safe. |
| `For 'round' pills, width must equal length` | A round pill has one diameter; enter it for both. If it isn't round, use `oblong`. |
| `Tube N: missing 'thickness'` | Add the missing line to that `[[tube]]` block. |
| `The config must list 1–6 tubes` | Add or remove `[[tube]]` blocks. |
