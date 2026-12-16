from pathlib import Path

import pytest

from sizing.build import load_config, main, write_firmware_header, write_scad_settings
from sizing.pills import PillSpec, SizingError, compute_geometry

ROOT = Path(__file__).resolve().parent.parent
TUBE = 'style = "{style}"\nlength = {l}\nwidth = {w}\nthickness = {t}\n'


def make_config(tmp_path, tubes):
    text = "".join("[[tube]]\n" + body for body in tubes)
    p = tmp_path / "config.toml"
    p.write_text(text)
    return p


def round_tube():
    return TUBE.format(style="round", l=10, w=10, t=4)


def test_example_config_loads():
    specs = load_config(ROOT / "config.toml")
    assert specs == [PillSpec("round", 10, 10, 4)] * 4


def test_scad_settings_written(tmp_path):
    geoms = [compute_geometry(s) for s in load_config(ROOT / "config.toml")]
    out = tmp_path / "settings.scad"
    write_scad_settings(geoms, out)
    text = out.read_text()
    assert "TUBE_COUNT = 4;" in text
    assert '["circle", 11, 11, "circle", 10.5, 10.5, 4.3, 6.3, "sharp"]' in text


def test_firmware_header_written(tmp_path):
    geoms = [compute_geometry(PillSpec("round", 10, 10, 4)), compute_geometry(PillSpec("softgel", 20, 9, 8))]
    out = tmp_path / "tube_config.h"
    write_firmware_header(geoms, out)
    text = out.read_text()
    assert "#define TUBE_COUNT 2" in text
    assert "{SPEED_NORMAL, SPEED_SLOW}" in text


@pytest.mark.parametrize(
    "tubes,expected",
    [
        ([], ["1–6 tubes"]),
        ([round_tube()] * 7, ["1–6 tubes"]),
        ([round_tube(), 'style = "round"\nlength = 10\nwidth = 10\n'], ["Tube 2", "thickness"]),
        ([round_tube(), round_tube(), TUBE.format(style="capsule", l=10, w=5, t=4)], ["Tube 3"]),
        ([TUBE.format(style="round", l='"ten"', w=10, t=4)], ["Tube 1", "length"]),
    ],
)
def test_config_errors_name_tube_and_field(tmp_path, tubes, expected):
    with pytest.raises(SizingError) as e:
        specs = load_config(make_config(tmp_path, tubes))
        for s in specs:
            compute_geometry(s)
    for word in expected:
        assert word in str(e.value)


def test_cli_exit_code_on_bad_pill(tmp_path, capsys):
    bad = make_config(tmp_path, [TUBE.format(style="round", l=0.8, w=0.8, t=0.4)])
    assert main(["--config", str(bad), "--no-stl", "--out", str(tmp_path)]) == 1
    assert capsys.readouterr().err.startswith("Tube 1:")


def test_cli_writes_both_files(tmp_path):
    cfg = make_config(tmp_path, [round_tube()])
    assert main(["--config", str(cfg), "--no-stl", "--out", str(tmp_path)]) == 0
    assert (tmp_path / "models/generated/settings.scad").exists()
    assert (tmp_path / "firmware/dispenser/tube_config.h").exists()
