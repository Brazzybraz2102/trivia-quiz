import shutil
import subprocess
from pathlib import Path

import pytest

from sizing.build import export_stls
from sizing.pills import PillSpec, compute_geometry

EXAMPLES = {
    "round": PillSpec("round", 10, 10, 4),
    "oblong": PillSpec("oblong", 20, 8, 6),
    "softgel": PillSpec("softgel", 20, 9, 8),
    "odd": PillSpec("odd", 12, 10, 5),
    "mini": PillSpec("mini", 4, 4, 2),
}
BIGGEST = PillSpec("softgel", 30, 30, 12)  # largest pocket the body must hold
COMMON = {"body.stl", "funnel.stl", "tray.stl", "panel.stl"}


@pytest.fixture(scope="session", autouse=True)
def need_openscad():
    if not shutil.which("openscad"):
        pytest.fail("OpenSCAD is not installed. Install it with: sudo apt-get install -y openscad")


def bounds(stl: Path):
    xs, ys, zs = [], [], []
    for line in stl.read_text().splitlines():
        parts = line.split()
        if parts and parts[0] == "vertex":
            x, y, z = map(float, parts[1:4])
            xs.append(x), ys.append(y), zs.append(z)
    assert xs, f"{stl.name} has no geometry"
    return (max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs))


@pytest.fixture(scope="session")
def rendered(tmp_path_factory):
    out = {}
    for style, spec in list(EXAMPLES.items()) + [("biggest", BIGGEST)]:
        d = tmp_path_factory.mktemp(style)
        out[style] = (d, export_stls([compute_geometry(spec)], d))
    return out


@pytest.mark.parametrize("style", list(EXAMPLES) + ["biggest"])
def test_every_style_renders(rendered, style):
    d, paths = rendered[style]
    names = {p.name for p in paths}
    assert {"tube_1.stl", "disc_1.stl"} | COMMON <= names
    for p in paths:
        assert p.stat().st_size > 0 and p.read_text().startswith("solid"), p.name


@pytest.mark.parametrize("style", list(EXAMPLES))
def test_flap_only_for_softgel(rendered, style):
    names = {p.name for p in rendered[style][1]}
    assert ("flap_1.stl" in names) == (style == "softgel")


@pytest.mark.parametrize("style", list(EXAMPLES) + ["biggest"])
def test_parts_fit_bed(rendered, style):
    for p in rendered[style][1]:
        x, y, _ = bounds(p)
        assert x <= 180 and y <= 180, f"{p.name} is {x:.0f} x {y:.0f} mm"


@pytest.mark.parametrize("style", list(EXAMPLES))
def test_disc_thickness_matches_geometry(rendered, style):
    g = compute_geometry(EXAMPLES[style])
    disc = next(p for p in rendered[style][1] if p.name == "disc_1.stl")
    assert bounds(disc)[2] == pytest.approx(g.disc_thickness, abs=0.05)


def test_six_tube_panel_fits_bed(tmp_path):
    paths = export_stls([compute_geometry(EXAMPLES["round"])] * 6, tmp_path, parts=["panel"])
    assert [p.name for p in paths] == ["panel.stl"]
    x, y, _ = bounds(paths[0])
    assert x <= 180 and y <= 180


# ---- assembly clearance checks -------------------------------------------
MODELS = Path(__file__).resolve().parent.parent / "models"
THICK = [
    PillSpec("softgel", 30, 30, 12),
    PillSpec("round", 30, 30, 12),
    PillSpec("oblong", 30, 15, 12),
    PillSpec("mini", 4.9, 4.9, 2),
    EXAMPLES["round"],
]


def overlap(tmp_path, a: str, b: str, geoms=None, op="intersection") -> bool:
    """True if OpenSCAD finds a solid where a and b overlap (op=intersection),
    or where a is not covered by b (op=difference)."""
    from sizing.models import _tubes_define

    geoms = geoms or [compute_geometry(EXAMPLES["round"])]
    src = tmp_path / "check.scad"
    src.write_text(
        f"include <{MODELS}/common.scad>\nuse <{MODELS}/assembly.scad>\n"
        f"TUBE_COUNT = {len(geoms)};\n{_tubes_define(geoms)};\n"
        f"{op}() {{ {a}; {b}; }}\n"
    )
    out = tmp_path / "check.stl"
    res = subprocess.run(["openscad", "-o", str(out), str(src)], capture_output=True, text=True)
    for bad in ("Can't open library", "unknown module", "unknown function", "unknown variable"):
        assert bad not in res.stderr, res.stderr[-1500:]
    if "top level object is empty" in res.stderr:
        return False
    assert res.returncode == 0, res.stderr[-1500:]
    return True


def test_funnel_clears_servo(tmp_path):
    assert not overlap(tmp_path, "placed_funnel()", "servo_envelope()")


def test_body_clears_servo(tmp_path):
    assert not overlap(tmp_path, "body_part()", "servo_envelope()")


@pytest.mark.parametrize("spec", THICK, ids=lambda s: f"{s.style}-{s.length:g}x{s.thickness:g}")
def test_disc_clears_body_and_tube(tmp_path, spec):
    geoms = [compute_geometry(spec)]
    assert not overlap(tmp_path, "placed_disc(TUBES[0])", "body_part()", geoms)
    assert not overlap(tmp_path, "placed_disc(TUBES[0])", "placed_tube(TUBES[0])", geoms)


@pytest.mark.parametrize("spec", THICK, ids=lambda s: f"{s.style}-{s.length:g}x{s.thickness:g}")
def test_pocket_path_runs_on_solid_floor(tmp_path, spec):
    # Everywhere the pocket travels (except over the drop hole) the floor must be solid.
    geoms = [compute_geometry(spec)]
    assert not overlap(tmp_path, "pocket_path_floor(TUBES[0])", "body_part()", geoms, op="difference")
