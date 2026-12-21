"""Tests for core.message: the rows of a short message drawn alone on the panel."""

import pytest

from matrix_apps.core.draw_commands import Text
from matrix_apps.core.message import FIRST_COLOR, OTHER_COLOR, UPDATING, message_rows, splash_lines, status_row


def test_the_splash_is_matrix_over_the_release():
    assert splash_lines("v0.4.1") == [("MATRIX", "large"), ("v0.4.1", "small")]


@pytest.mark.parametrize("release", [None, ""])
def test_the_splash_says_dev_for_a_board_with_no_release(release):
    assert splash_lines(release) == [("MATRIX", "large"), ("dev", "small")]


def test_one_row_is_centred_both_ways():
    # UPDATING is 8 large characters of 6 pixels and 7 high, on a 64 x 32 panel.
    assert message_rows(UPDATING) == [Text(x=8, y=12, text="UPDATING", color=FIRST_COLOR, size="large")]


def test_two_rows_are_centred_as_one_block_and_the_second_is_grey():
    rows = message_rows(splash_lines("v0.4.1"))
    # The block is 7 + 3 + 5 = 15 high, so it starts at (32 - 15) // 2 = 8; v0.4.1 is 6 small characters of 4 pixels.
    assert rows == [
        Text(x=14, y=8, text="MATRIX", color=FIRST_COLOR, size="large"),
        Text(x=20, y=18, text="v0.4.1", color=OTHER_COLOR, size="small"),
    ]


def test_a_row_wider_than_the_panel_starts_at_the_left_edge():
    assert message_rows([("v" + "1" * 30, "small")])[0].x == 0


def test_an_unknown_size_is_refused():
    with pytest.raises(KeyError):
        message_rows([("x", "huge")])


@pytest.mark.parametrize("text", ["no wifi", "no ip address", "no internet"])
def test_a_status_row_is_small_grey_centred_and_on_the_bottom_edge(text):
    row = status_row(text)
    # Each character takes 4 pixels, as the width of the panel is centred on text_pixel_width.
    assert row == Text(x=(64 - len(text) * 4) // 2, y=27, text=text, color=OTHER_COLOR, size="small")
    assert row.y + 5 == 32


@pytest.mark.parametrize("text", ["no wifi", "no ip address", "no internet"])
def test_a_status_row_is_below_the_splash_block_and_inside_the_panel(text):
    splash_bottom = max(row.y + (7 if row.size == "large" else 5) for row in message_rows(splash_lines("v0.4.1")))
    row = status_row(text)
    assert row.y >= splash_bottom
    assert row.x >= 0
    assert row.x + len(text) * 4 <= 64
