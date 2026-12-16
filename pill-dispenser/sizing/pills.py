"""Pill measurements -> tube and disc sizes, with the one-pill-at-a-time rules.

All sizes are in millimetres.
"""
from dataclasses import dataclass

STYLES = ("round", "oblong", "softgel", "odd", "mini")

MIN_LENGTH, MAX_LENGTH = 3.0, 30.0
MIN_THICKNESS, MAX_THICKNESS = 2.0, 12.0
MINI_LIMIT = 5.0  # pills shorter than this must use the mini style

RANGE_TEXT = (
    f"Pills must be length {MIN_LENGTH:g}–{MAX_LENGTH:g} mm and "
    f"thickness {MIN_THICKNESS:g}–{MAX_THICKNESS:g} mm "
    "(measure in millimetres, not centimetres)."
)


class SizingError(ValueError):
    """A pill can't be handled safely by the requested style."""


@dataclass(frozen=True)
class PillSpec:
    style: str
    length: float  # diameter for round/mini, longest size for odd
    width: float  # equals length for round/mini, shortest size for odd
    thickness: float


@dataclass(frozen=True)
class Geometry:
    tube_shape: str  # "circle" | "stadium"
    tube_l: float
    tube_w: float
    pocket_shape: str  # "circle" | "stadium"
    pocket_l: float
    pocket_w: float
    pocket_depth: float
    disc_thickness: float
    edge: str  # "sharp" | "flap"
    speed: str  # "normal" | "slow" | "mini"


def _validate(spec: PillSpec) -> None:
    if spec.style not in STYLES:
        raise SizingError(f"Unknown style '{spec.style}'. Use one of: {', '.join(STYLES)}.")
    if not MIN_LENGTH <= spec.length <= MAX_LENGTH:
        raise SizingError(f"Length {spec.length:g} mm is out of range. {RANGE_TEXT}")
    if not MIN_THICKNESS <= spec.thickness <= MAX_THICKNESS:
        raise SizingError(f"Thickness {spec.thickness:g} mm is out of range. {RANGE_TEXT}")
    if not 0 < spec.width <= spec.length:
        raise SizingError(
            f"Width {spec.width:g} mm must be more than 0 and no larger than length. {RANGE_TEXT}"
        )
    if spec.style in ("round", "mini") and spec.width != spec.length:
        raise SizingError(f"For '{spec.style}' pills, width must equal length (the diameter).")
    if spec.length < MINI_LIMIT and spec.style != "mini":
        raise SizingError(f"Pills under {MINI_LIMIT:g} mm need the 'mini' style.")
    if spec.style == "mini" and spec.length >= MINI_LIMIT:
        raise SizingError(f"The 'mini' style is only for pills under {MINI_LIMIT:g} mm; use 'round'.")
    if spec.style == "odd" and spec.width <= spec.length / 2:
        raise SizingError("This pill is too long and narrow for 'odd'; use 'oblong'.")


def _disc(depth: float, floor: float, minimum: float) -> float:
    return max(minimum, depth + floor)


def compute_geometry(spec: PillSpec) -> Geometry:
    _validate(spec)
    L, W, T = spec.length, spec.width, spec.thickness
    s = spec.style
    if s == "round":
        g = Geometry("circle", L + 1, L + 1, "circle", L + 0.5, L + 0.5, T + 0.3, _disc(T + 0.3, 2, 4), "sharp", "normal")
    elif s == "oblong":
        g = Geometry("stadium", L + 1, W + 1, "stadium", L + 0.5, W + 0.5, T + 0.3, _disc(T + 0.3, 2, 4), "sharp", "normal")
    elif s == "softgel":
        d = 1.1 * T
        g = Geometry("stadium", L + 1.5, W + 1.5, "stadium", L + 0.8, W + 0.8, d, _disc(d, 2, 4), "flap", "slow")
    elif s == "odd":
        g = Geometry("circle", L + 1, L + 1, "circle", L + 0.8, L + 0.8, T + 0.3, _disc(T + 0.3, 2, 4), "sharp", "normal")
    else:  # mini
        g = Geometry("circle", L + 0.8, L + 0.8, "circle", L + 0.4, L + 0.4, T + 0.3, _disc(T + 0.3, 3, 5), "sharp", "mini")
    _check_one_pill(spec, g)
    return g


def _check_one_pill(spec: PillSpec, g: Geometry) -> None:
    hint = " Use 'oblong' for this pill." if spec.style == "odd" else ""
    if g.pocket_depth >= 2 * spec.thickness:
        raise SizingError("Pocket would be deep enough for two stacked pills." + hint)
    if g.pocket_w >= 2 * spec.width or g.pocket_l >= 2 * spec.length:
        raise SizingError("Pocket would be wide enough for two pills side by side." + hint)
