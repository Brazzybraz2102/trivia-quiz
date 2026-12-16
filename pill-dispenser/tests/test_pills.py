import pytest

from sizing.pills import PillSpec, SizingError, compute_geometry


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
    assert (g.edge, g.speed) == ("flap", "slow")
    assert g.pocket_depth == pytest.approx(8.8)


def test_odd_geometry():
    g = compute_geometry(PillSpec("odd", 12, 10, 5))
    assert (g.tube_shape, g.tube_l, g.pocket_l) == ("circle", 13, pytest.approx(12.8))


def test_mini_has_raised_floor():
    g = compute_geometry(PillSpec("mini", 4, 4, 2))
    assert g.disc_thickness == pytest.approx(5.3) and g.speed == "mini"


@pytest.mark.parametrize(
    "spec",
    [PillSpec(s, 10, 10, 4) for s in ("round", "oblong", "softgel", "odd")]
    + [PillSpec("mini", 4, 4, 2), PillSpec("oblong", 30, 6, 2)],
)
def test_one_pill_rules_hold(spec):
    g = compute_geometry(spec)
    assert g.pocket_depth < 2 * spec.thickness
    assert g.pocket_w < 2 * spec.width and g.pocket_l < 2 * spec.length


def test_odd_refuses_long_pill_and_names_oblong():
    with pytest.raises(SizingError, match="oblong"):
        compute_geometry(PillSpec("odd", 20, 8, 5))


def test_odd_just_over_half_still_refused_with_oblong():
    # width > length/2 but pocket (length+0.8) would still fit two side by side
    with pytest.raises(SizingError, match="oblong"):
        compute_geometry(PillSpec("odd", 20, 10.2, 5))


def test_small_pill_requires_mini():
    with pytest.raises(SizingError, match="mini"):
        compute_geometry(PillSpec("round", 4, 4, 2))
    with pytest.raises(SizingError, match="under 5"):
        compute_geometry(PillSpec("mini", 6, 6, 3))


@pytest.mark.parametrize("l,w,t", [(0.8, 0.8, 0.4), (0, 5, 3), (-5, 5, 3), (31, 8, 5), (10, 10, 13)])
def test_rejects_out_of_range(l, w, t):
    with pytest.raises(SizingError) as e:
        compute_geometry(PillSpec("round" if l == w else "oblong", l, w, t))
    assert "length 3–30 mm" in str(e.value) and "thickness 2–12 mm" in str(e.value)


def test_unknown_style():
    with pytest.raises(SizingError, match="round, oblong, softgel, odd, mini"):
        compute_geometry(PillSpec("capsule", 10, 5, 5))


def test_round_width_must_equal_length():
    with pytest.raises(SizingError):
        compute_geometry(PillSpec("round", 10, 8, 4))


def test_width_cannot_exceed_length():
    with pytest.raises(SizingError):
        compute_geometry(PillSpec("oblong", 8, 10, 4))


@pytest.mark.parametrize(
    "spec,field",
    [
        (PillSpec("round", 0.8, 0.8, 4), "length"),
        (PillSpec("round", 31, 31, 4), "length"),
        (PillSpec("round", 10, 10, 13), "thickness"),
        (PillSpec("round", 10, 10, 0.4), "thickness"),
        (PillSpec("oblong", 10, 0, 4), "width"),
        (PillSpec("oblong", 10, -3, 4), "width"),
    ],
)
def test_range_error_names_field_and_range(spec, field):
    with pytest.raises(SizingError) as e:
        compute_geometry(spec)
    msg = str(e.value)
    assert msg.lower().startswith(field)
    assert "length 3–30 mm" in msg and "thickness 2–12 mm" in msg
