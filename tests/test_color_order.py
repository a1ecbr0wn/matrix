import pytest

from matrix_apps.core.color_order import (
    check_brightness,
    check_color_mode,
    panel_color,
    scale_color,
)

MODES = ["RGB", "RBG", "GRB", "GBR", "BRG", "BGR"]
# The panel shows sent channel i as the colour channel named by mode[i], so a mode is right when that
# reading of the sent value gives back the intended colour.


def _channels(value):
    return (value >> 16) & 0xFF, (value >> 8) & 0xFF, value & 0xFF


@pytest.mark.parametrize("mode", MODES)
def test_valid_modes_are_returned(mode):
    assert check_color_mode(mode) == mode


@pytest.mark.parametrize("mode", ["rgb", "RRG", "RG", "RGBA", "", None, "XYZ"])
def test_invalid_modes_are_rejected_naming_the_value(mode):
    with pytest.raises(ValueError) as error:
        check_color_mode(mode)
    assert repr(mode) in str(error.value)


def test_rgb_leaves_the_colour_unchanged():
    assert panel_color(0xE1251B, "RGB") == 0xE1251B


def test_brg_sends_blue_red_green():
    assert panel_color(0xE1251B, "BRG") == 0x1BE125


def test_gbr_sends_green_blue_red():
    # BRG and GBR are each other's inverse, so this and the BRG literal together pin the direction.
    assert panel_color(0xE1251B, "GBR") == 0x251BE1


def test_each_mode_sends_the_channels_it_names():
    red, green, blue = 0x11, 0x22, 0x33
    by_letter = {"R": red, "G": green, "B": blue}
    for mode in MODES:
        sent = _channels(panel_color(0x112233, mode))
        assert sent == tuple(by_letter[letter] for letter in mode)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("grey", [0x000000, 0xA0A0A0, 0xFFFFFF])
def test_grey_is_unchanged_by_every_mode(mode, grey):
    assert panel_color(grey, mode) == grey


@pytest.mark.parametrize("mode", MODES)
def test_panel_shows_the_intended_colour(mode):
    # The panel puts sent channel i where mode[i] says, so undoing that gives back the design colour.
    intended = {"R": 0xDC, "G": 0x24, "B": 0x1F}
    sent = _channels(panel_color(0xDC241F, mode))
    shown = {letter: sent[index] for index, letter in enumerate(mode)}
    assert shown == intended


@pytest.mark.parametrize("value", [0.0, 0.25, 1.0, 1, 0])
def test_valid_brightnesses_are_returned(value):
    assert check_brightness(value) == value


@pytest.mark.parametrize("value", [-0.1, 1.01, 200, "1", None, True])
def test_invalid_brightnesses_are_rejected_naming_the_value(value):
    with pytest.raises(ValueError, match="display.brightness"):
        check_brightness(value)


def test_full_brightness_leaves_a_colour_unchanged():
    assert scale_color(0xE1251B, 1.0) == 0xE1251B


def test_zero_brightness_is_black():
    assert scale_color(0xE1251B, 0.0) == 0


def test_each_channel_is_scaled_and_rounded():
    assert scale_color(0xFF8000, 0.5) == 0x804000
    assert scale_color(0x0A0A0A, 0.25) == 0x030303


def test_scaling_never_overflows_a_channel():
    assert scale_color(0xFFFFFF, 1.0) == 0xFFFFFF
