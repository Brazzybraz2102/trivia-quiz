import shutil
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
