import re

import pytest

from matrix_apps.core.pixel_icons import (
    ICON_PALETTES,
    ICONS,
    icon_layer_rows,
    icon_palette_colors,
    icon_pixels,
    icon_size,
)

TINT = "#3cff5a"


def test_rows_are_integers_in_the_icons_own_layout():
    rows = icon_layer_rows("tfl_roundel")
    assert all(isinstance(value, int) for row in rows for value in row)
    assert rows[0] == [0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0]
    assert 2 in rows[5]  # the roundel's bar uses the second layer


@pytest.mark.parametrize("name", ICONS)
def test_rows_match_the_icons_size(name):
    rows = icon_layer_rows(name)
    width, height = icon_size(name)
    assert len(rows) == height
    assert max(len(row) for row in rows) == width


@pytest.mark.parametrize("name", ICONS)
def test_every_lit_layer_has_a_colour_and_fits_the_bitmap(name):
    # What the board needs: a Bitmap raises for a value >= its value_count, and a lit pixel whose palette entry
    # is None would be invisible.
    values = {value for row in icon_layer_rows(name) for value in row} - {0}
    colors = icon_palette_colors(name, TINT)
    assert max(values) < len(colors)
    assert all(colors[value] is not None for value in values)
    assert colors[0] is None


@pytest.mark.parametrize("name", ICONS)
def test_palette_colours_are_hex_strings_the_renderer_can_parse(name):
    for color in icon_palette_colors(name, TINT):
        assert color is None or re.fullmatch(r"#[0-9a-f]{6}", color)


@pytest.mark.parametrize("name", ICONS)
def test_the_lit_pixels_of_every_layer_match_the_simulators(name):
    rows = icon_layer_rows(name)
    for layer in range(1, len(icon_palette_colors(name, TINT))):
        lit = {(col, row) for row, values in enumerate(rows) for col, value in enumerate(values) if value == layer}
        assert lit == set(icon_pixels(name, str(layer)))


def test_a_single_colour_icon_has_a_transparent_unlit_entry_and_the_tint():
    assert icon_palette_colors("bus", TINT) == [None, TINT]


def test_the_roundel_keeps_its_fixed_colours_and_ignores_the_tint():
    assert icon_palette_colors("tfl_roundel", TINT) == [
        None,
        ICON_PALETTES["tfl_roundel"]["1"],
        ICON_PALETTES["tfl_roundel"]["2"],
    ]


def test_a_layer_the_palette_does_not_cover_takes_the_tint(monkeypatch):
    monkeypatch.setitem(ICONS, "two_tone", ["012", "210"])
    monkeypatch.setitem(ICON_PALETTES, "two_tone", {"1": "#112233"})
    assert icon_palette_colors("two_tone", TINT) == [None, "#112233", TINT]


def test_an_unused_layer_below_the_highest_is_none(monkeypatch):
    monkeypatch.setitem(ICONS, "gap", ["030"])
    assert icon_palette_colors("gap", TINT) == [None, None, None, TINT]


def test_an_unknown_icon_draws_the_cloud():
    assert icon_layer_rows("no_such_icon") == icon_layer_rows("cloud")
    assert icon_palette_colors("no_such_icon", TINT) == icon_palette_colors("cloud", TINT)


def test_the_github_icon_is_the_ring_around_a_cat():
    assert icon_size("github") == (15, 15)
    assert ICONS["github"] == [
        "000011111110000",
        "001100000001100",
        "010010000010010",
        "100011000110001",
        "100011111110001",
        "100111111111001",
        "100111111111001",
        "100111111111001",
        "100111111111001",
        "100011111110001",
        "101000111000001",
        "100110111000001",
        "010001111100010",
        "001100111001100",
        "000011111110000",
    ]


def test_the_calendar_is_a_square_page_with_a_red_header_and_a_tinted_body():
    rows = icon_layer_rows("calendar")
    assert icon_size("calendar") == (11, 11)
    assert {value for row in rows for value in row} == {0, 1, 2}
    assert icon_palette_colors("calendar", TINT) == [None, TINT, "#dc241f"]
    # The header band is the two full rows of layer 2, directly under the binder rings.
    assert rows[1] == rows[2] == [2] * 11
    assert rows[0].count(1) == 2


def test_the_clock_is_a_square_ring_with_two_hands():
    rows = icon_layer_rows("clock")
    assert icon_size("clock") == (11, 11)
    assert {value for row in rows for value in row} == {0, 1}
    assert icon_palette_colors("clock", TINT) == [None, TINT]
    # The ring is the same top to bottom, and its sides are the full middle rows' outer pixels.
    assert rows[0] == rows[10]
    assert rows[1] == rows[9]
    assert rows[2][1] == rows[2][9] == 1
    assert all(row[0] == 1 and row[10] == 1 for row in rows[3:8])
    # The minute hand runs up from the centre, the hour hand to the right of it.
    assert [rows[r][5] for r in range(2, 6)] == [1, 1, 1, 1]
    assert rows[5][6:8] == [1, 1]


def test_the_chart_icon_is_grey_axes_under_a_green_line_and_fits_the_icon_area():
    assert icon_size("chart") == (15, 13)
    assert icon_palette_colors("chart", TINT) == [None, "#a0a0a0", "#00ff4a"]
    rows = icon_layer_rows("chart")
    assert all(row[0] == 1 for row in rows)  # the vertical axis
    assert rows[-1] == [1] * 15  # the horizontal axis
    assert 2 in rows[1]  # the line reaches the top right


def test_the_small_chart_icon_is_the_same_picture_in_less_room():
    assert icon_size("chart_small") == (11, 9)
    assert icon_palette_colors("chart_small", TINT) == icon_palette_colors("chart", TINT)
    rows = icon_layer_rows("chart_small")
    assert all(row[0] == 1 for row in rows)
    assert rows[-1] == [1] * 11
    assert 2 in rows[0]  # the line reaches the top right
