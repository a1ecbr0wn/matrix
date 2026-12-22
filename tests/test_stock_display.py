"""Tests for core.stock_display: the price and change as text, and where the apps put their rows."""

import pytest

from matrix_apps.core.draw_commands import CHAR_ADVANCE, Text
from matrix_apps.core.layout import MATRIX_HEIGHT, MATRIX_WIDTH
from matrix_apps.core.stock_chart import DOWN_COLOR, FLAT_COLOR, UP_COLOR
from matrix_apps.core.stock_display import (
    COUNTS,
    TICKER_COLOR,
    change_text,
    chart_header,
    direction_color,
    list_texts,
    price_text,
)
from matrix_apps.core.stock_quote import DOWN, FLAT, UP, Quote

_HEIGHT = {"large": 7, "small": 5}


def _quote(price, previous_close=100, decimals=2):
    return Quote(price, previous_close, "USD", decimals, [], (0, 1), (0, 1))


# --- price_text and change_text


def test_a_price_has_the_decimals_yahoo_quotes_it_with():
    assert price_text(_quote(391.54)) == "391.54"
    assert price_text(_quote(1.2776, decimals=4)) == "1.2776"
    assert price_text(_quote(5, decimals=2)) == "5.00"
    assert price_text(_quote(7349.16)) == "7349.16"


def test_a_price_too_wide_for_the_area_drops_its_decimals():
    # 8 small characters are 32 pixels, the width of the icon area.
    assert price_text(_quote(95432.1)) == "95432.10"
    assert price_text(_quote(123456.789)) == "123457"


def test_a_price_too_wide_even_without_decimals_is_two_dashes_not_a_wrong_number():
    assert price_text(_quote(12345678901.5)) == "--"
    assert price_text(_quote(1234567.5)) == "1234568"  # 7 characters are 27 pixels, which fits


def test_a_price_is_checked_against_the_width_it_is_given():
    assert price_text(_quote(391.54), max_pixels=20) == "392"
    assert price_text(_quote(391.54), max_pixels=24) == "391.54"


@pytest.mark.parametrize(
    ("price", "decimals", "text"),
    [(102.05, 2, "+2.05%"), (99.5, 2, "-0.50%"), (99.5, 1, "-0.5%"), (110, 1, "+10.0%"), (100, 2, "0.00%")],
)
def test_the_change_is_signed_and_a_percentage(price, decimals, text):
    assert change_text(_quote(price), decimals) == text


def test_a_change_that_shows_as_zero_has_no_sign():
    assert change_text(_quote(99.996), 2) == "0.00%"  # not -0.00%
    assert change_text(_quote(100.004), 2) == "0.00%"
    assert change_text(_quote(99.96), 1) == "0.0%"


def test_the_colours_follow_the_direction():
    assert direction_color(UP) == UP_COLOR
    assert direction_color(DOWN) == DOWN_COLOR
    assert direction_color(FLAT) == FLAT_COLOR


# --- chart_header


def test_a_short_ticker_is_large_and_centred_with_the_second_line_beneath_it():
    ticker, second = chart_header("TSLA", "391.54", UP_COLOR)
    assert ticker == Text(x=4, y=1, text="TSLA", color=TICKER_COLOR, size="large")  # 4 large characters are 24 pixels
    assert second == Text(x=4, y=9, text="391.54", color=UP_COLOR, size="small")  # 6 small characters are 24 pixels


def test_a_five_character_ticker_is_still_large():
    ticker, _second = chart_header("GOOGL", "1.00", UP_COLOR)
    assert ticker.size == "large"
    assert ticker.x + 5 * CHAR_ADVANCE["large"] <= 32


def test_a_longer_ticker_is_small_and_cut_at_eight_characters():
    ticker, _second = chart_header("GBPUSD=X", "1.2776", UP_COLOR)
    assert ticker.size == "small"
    assert ticker.text == "GBPUSD=X"
    assert ticker.x == 0  # 8 small characters are the 32 pixels of the area
    ticker, _second = chart_header("VERYLONGTICKER", "1.00", UP_COLOR)
    assert ticker.text == "VERYLONG"


@pytest.mark.parametrize("label", ["A", "TSLA", "GOOGL", "GBPUSD=X", "VERYLONGTICKER"])
def test_both_lines_fit_the_icon_area(label):
    for text in chart_header(label, "95432.10", DOWN_COLOR):
        assert text.x >= 0
        assert text.x + len(text.text) * CHAR_ADVANCE[text.size] - 1 <= 32
        assert text.y + _HEIGHT[text.size] <= 16


def test_the_header_can_be_shifted_into_the_icon_area_on_the_panel():
    plain = chart_header("TSLA", "391.54", UP_COLOR)
    shifted = chart_header("TSLA", "391.54", UP_COLOR, offset_x=32)
    assert [text.x for text in shifted] == [text.x + 32 for text in plain]
    assert [text.y for text in shifted] == [text.y for text in plain]


def test_the_second_line_is_below_the_ticker():
    ticker, second = chart_header("TSLA", "1.00", UP_COLOR)
    assert second.y >= ticker.y + _HEIGHT[ticker.size]


# --- list_texts


def _rows(count, value="-0.4%", color=DOWN_COLOR, label="SP500"):
    return [(label, value, color)] * count


def _texts_of(rows):
    return [(text.text, text.y, text.size) for text in rows]


def test_two_symbols_in_the_strip_are_large_rows_at_the_strips_rows():
    texts = list_texts(_rows(2), "strip")
    assert [text.y for text in texts] == [16, 16, 24, 24]
    assert {text.size for text in texts} == {"large"}


def test_three_symbols_in_the_strip_are_small_rows_with_no_gap():
    texts = list_texts(_rows(3), "strip")
    assert [text.y for text in texts] == [16, 16, 21, 21, 26, 26]
    assert {text.size for text in texts} == {"small"}


def test_four_symbols_fill_the_panel_with_large_rows():
    texts = list_texts(_rows(4), "full")
    assert [text.y for text in texts] == [0, 0, 8, 8, 16, 16, 24, 24]
    assert {text.size for text in texts} == {"large"}


@pytest.mark.parametrize(("count", "first_y"), [(2, 8), (3, 4)])
def test_fewer_symbols_in_full_mode_are_centred_top_to_bottom(count, first_y):
    texts = list_texts(_rows(count), "full")
    assert texts[0].y == first_y
    last = texts[-1].y + 7
    assert abs(first_y - (MATRIX_HEIGHT - last)) <= 1  # the same space above and below, give or take a pixel


def test_each_row_is_the_ticker_on_the_left_and_the_change_on_the_right_in_the_rows_colour():
    ticker, change = list_texts(_rows(2), "full")[:2]
    assert ticker.text == "SP500"
    assert ticker.x == 1
    assert change.text == "-0.4%"
    assert change.x == MATRIX_WIDTH - len("-0.4%") * CHAR_ADVANCE["large"]  # the last pixel is at column 62
    assert ticker.color == change.color == DOWN_COLOR


def test_a_ticker_is_cut_to_leave_room_for_the_change():
    # "-0.4%" takes 30 pixels, leaving room for 5 large characters; a 6 character ticker loses its last.
    ticker, _change = list_texts([("NASDAQ", "-0.4%", DOWN_COLOR)] * 2, "full")[:2]
    assert ticker.text == "NASDA"
    # A wider change leaves room for fewer.
    ticker, _change = list_texts([("NASDAQ", "+10.5%", UP_COLOR)] * 2, "full")[:2]
    assert ticker.text == "NASD"


@pytest.mark.parametrize(("mode", "count"), [("strip", 2), ("strip", 3), ("full", 2), ("full", 3), ("full", 4)])
@pytest.mark.parametrize("value", ["--", "0.0%", "-0.4%", "+12.3%", "-100.0%"])
@pytest.mark.parametrize("label", ["A", "SP500", "NASDAQ", "GBPUSD=X", "A" * 20])
def test_every_row_is_inside_the_panel_and_the_texts_do_not_overlap(mode, count, value, label):
    texts = list_texts(_rows(count, value, UP_COLOR, label), mode)
    for text in texts:
        width = len(text.text) * CHAR_ADVANCE[text.size] - 1
        assert text.x >= 0
        assert text.x + width <= MATRIX_WIDTH - 1
        assert text.y + _HEIGHT[text.size] <= MATRIX_HEIGHT
    for ticker, change in zip(texts[::2], texts[1::2], strict=True):
        ticker_end = ticker.x + len(ticker.text) * CHAR_ADVANCE[ticker.size] - 1
        assert ticker_end < change.x


@pytest.mark.parametrize(
    ("mode", "count"), [("strip", 0), ("strip", 1), ("strip", 4), ("full", 0), ("full", 1), ("full", 5)]
)
def test_an_unsupported_number_of_rows_is_refused(mode, count):
    with pytest.raises(ValueError):
        list_texts(_rows(count), mode)


def test_an_unknown_mode_is_refused():
    with pytest.raises(ValueError):
        list_texts(_rows(2), "wide")


@pytest.mark.parametrize("mode", ["strip", "full"])
def test_the_counts_are_exactly_the_numbers_of_rows_that_have_a_layout(mode):
    low, high = COUNTS[mode]
    for count in range(8):
        if low <= count <= high:
            list_texts(_rows(count), mode)
        else:
            with pytest.raises(ValueError):
                list_texts(_rows(count), mode)
