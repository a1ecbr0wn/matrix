"""Tests for core.stock_chart: the day's graph as the layer rows of a Grid."""

import json
from pathlib import Path

import pytest

from matrix_apps.core.stock_chart import (
    BASELINE,
    DOWN_COLOR,
    DOWN_FILL,
    FLAT_COLOR,
    FLAT_FILL,
    UP_COLOR,
    UP_FILL,
    chart_colors,
    chart_direction,
    chart_rows,
)
from matrix_apps.core.stock_quote import DOWN, FLAT, UP, Quote, parse_chart

WIDTH = 64
HEIGHT = 15
FIXTURES = Path(__file__).parent / "fixtures" / "yahoo"


def _quote(points, previous_close, session=(0, 63)):
    """A Quote over a session of 64 seconds, so a point at second t is in column t."""
    return Quote(points[-1][1] if points else previous_close, previous_close, "USD", 2, list(points), session, session)


def _column(rows, x, layer="1"):
    """The row numbers that hold `layer` in column x."""
    return [y for y, row in enumerate(rows) if row[x] == layer]


def _cells(rows, layer="1"):
    return {(x, y) for y, row in enumerate(rows) for x, char in enumerate(row) if char == layer}


def test_the_rows_are_height_strings_of_width_layer_digits():
    rows = chart_rows(_quote([(0, 100), (31, 110), (63, 105)], 102), WIDTH, HEIGHT)
    assert len(rows) == HEIGHT
    assert all(len(row) == WIDTH for row in rows)
    assert set("".join(rows)) <= set("0123")


def test_the_highest_price_is_at_the_top_and_the_lowest_at_the_bottom():
    rows = chart_rows(_quote([(0, 100), (10, 120), (20, 90)], 100), WIDTH, HEIGHT)
    assert min(_column(rows, 10)) == 0  # 120 is the highest, and nothing is drawn above it
    assert min(y for _x, y in _cells(rows)) == 0
    assert max(_column(rows, 20)) == HEIGHT - 1  # 90 is the lowest, and nothing is drawn below it
    assert max(y for _x, y in _cells(rows)) == HEIGHT - 1


def test_a_steep_step_is_a_vertical_line_with_no_gap():
    rows = chart_rows(_quote([(0, 90), (1, 120)], 105), WIDTH, HEIGHT)
    assert _column(rows, 0) == [HEIGHT - 1]
    assert _column(rows, 1) == list(range(HEIGHT))  # from the top to where the line came from, in one run


def test_the_line_is_connected_across_a_gap_in_time():
    rows = chart_rows(_quote([(0, 100), (40, 110)], 100), WIDTH, HEIGHT)
    cells = _cells(rows)
    columns = sorted({x for x, _y in cells})
    assert columns == list(range(41))  # a pixel in every column between the two points


def test_the_session_fills_the_x_axis_in_proportion():
    rows = chart_rows(_quote([(0, 100), (31, 105)], 100, session=(0, 63)), WIDTH, HEIGHT)
    assert max(x for x, _y in _cells(rows)) == 31  # half the session has gone, so the right half is empty
    rows = chart_rows(_quote([(0, 100), (200, 105)], 100, session=(0, 400)), WIDTH, HEIGHT)
    assert max(x for x, _y in _cells(rows)) == round(200 / 400 * (WIDTH - 1))


def test_a_time_outside_the_session_is_drawn_at_the_nearest_edge():
    rows = chart_rows(_quote([(-50, 100), (500, 110)], 100, session=(0, 63)), WIDTH, HEIGHT)
    xs = {x for x, _y in _cells(rows)}
    assert min(xs) == 0
    assert max(xs) == WIDTH - 1


def test_the_previous_close_is_a_dotted_line_inside_the_graph():
    rows = chart_rows(_quote([(0, 100), (63, 110)], 105), WIDTH, HEIGHT)
    baseline_rows = {y for x, y in _cells(rows, "2")}
    assert len(baseline_rows) == 1
    (row,) = baseline_rows
    assert 0 < row < HEIGHT - 1
    xs = [x for x in range(WIDTH) if rows[row][x] == "2"]
    assert xs[:3] == [xs[0], xs[0] + 2, xs[0] + 4]  # every other column


def test_the_axis_stretches_to_hold_a_previous_close_outside_the_days_range():
    rows = chart_rows(_quote([(0, 110), (63, 120)], 100), WIDTH, HEIGHT)
    assert {y for _x, y in _cells(rows, "2")} == {HEIGHT - 1}  # the baseline is at the bottom, the line above it
    assert min(_column(rows, 0)) < HEIGHT - 1


def test_the_line_is_drawn_over_the_baseline():
    rows = chart_rows(_quote([(0, 100), (63, 100)], 100), WIDTH, HEIGHT)
    assert len(_cells(rows)) == WIDTH  # the line fills the baseline's row from end to end
    assert not _cells(rows, "2")  # so no dot of the baseline shows


def test_a_flat_day_does_not_divide_by_zero_and_sits_in_the_middle():
    rows = chart_rows(_quote([(0, 100), (30, 100), (63, 100)], 100), WIDTH, HEIGHT)
    assert {y for _x, y in _cells(rows)} == {HEIGHT // 2}


def test_one_point_is_one_pixel():
    rows = chart_rows(_quote([(10, 100)], 90), WIDTH, HEIGHT)
    assert len(_cells(rows)) == 1


def test_no_points_leaves_only_the_baseline():
    rows = chart_rows(_quote([], 100), WIDTH, HEIGHT)
    assert not _cells(rows)
    assert len({y for _x, y in _cells(rows, "2")}) == 1


def test_a_session_of_no_length_does_not_divide_by_zero():
    rows = chart_rows(_quote([(5, 100), (5, 110)], 100, session=(5, 5)), WIDTH, HEIGHT)
    assert {x for x, _y in _cells(rows)} == {0}


@pytest.mark.parametrize("name", ["tsla_15m.json", "gspc_15m.json", "vod_l_15m.json", "gbpusd_15m.json"])
def test_a_real_answer_makes_a_graph(name):
    quote = parse_chart(json.loads((FIXTURES / name).read_text()))
    rows = chart_rows(quote, WIDTH, HEIGHT)
    assert len(rows) == HEIGHT
    assert _cells(rows)
    assert _cells(rows, "2")


# --- colours


def test_the_line_is_up_when_the_last_close_is_at_or_above_the_previous_close_and_down_below_it():
    assert chart_direction(_quote([(0, 90), (63, 101)], 100)) == UP
    assert chart_direction(_quote([(0, 110), (63, 100)], 100)) == UP  # level counts as up
    assert chart_direction(_quote([(0, 110), (63, 99)], 100)) == DOWN


def test_the_layers_are_coloured_by_direction():
    assert chart_colors(UP) == [None, UP_COLOR, BASELINE, UP_FILL]
    assert chart_colors(DOWN) == [None, DOWN_COLOR, BASELINE, DOWN_FILL]
    assert chart_colors(FLAT) == [None, FLAT_COLOR, BASELINE, FLAT_FILL]


@pytest.mark.parametrize(("line", "fill"), [(UP_COLOR, UP_FILL), (DOWN_COLOR, DOWN_FILL), (FLAT_COLOR, FLAT_FILL)])
def test_the_fill_is_the_lines_colour_at_a_quarter_of_its_brightness(line, fill):
    for full, dim in zip(_channels(line), _channels(fill)):
        assert dim == round(full * 0.25)


def _channels(color):
    return [int(color[index : index + 2], 16) for index in (1, 3, 5)]


# --- the fill under the line


def test_the_area_under_the_line_is_filled_and_nothing_above_it_or_beyond_it():
    rows = chart_rows(_quote([(0, 100), (10, 120), (20, 90)], 100), WIDTH, HEIGHT)
    line, fill, baseline = _cells(rows, "1"), _cells(rows, "3"), _cells(rows, "2")
    for x in range(21):
        in_column = [y for column, y in line if column == x]
        bottom, top = max(in_column), min(in_column)
        below = {(x, y) for y in range(bottom + 1, HEIGHT)}
        assert below <= fill | baseline  # everything below the line is fill, or a dot of the baseline
        assert not any(cell in fill for cell in {(x, y) for y in range(top + 1)})
    assert not any(x > 20 for x, _y in fill)  # no fill where there is no line yet


def test_the_line_is_never_replaced_by_the_fill():
    rows = chart_rows(_quote([(0, 100), (10, 120), (20, 90)], 100), WIDTH, HEIGHT)
    assert not _cells(rows, "1") & _cells(rows, "3")


def test_the_baseline_shows_over_the_fill():
    # Every close is above the previous close, so the dotted baseline is on the bottom row, under the whole fill.
    rows = chart_rows(_quote([(0, 110), (63, 120)], 100), WIDTH, HEIGHT)
    bottom = rows[HEIGHT - 1]
    assert all(bottom[x] == "2" for x in range(0, WIDTH, 2))
    assert all(bottom[x] == "3" for x in range(1, WIDTH, 2))


def test_a_flat_day_fills_below_its_line():
    rows = chart_rows(_quote([(0, 100), (63, 100)], 100), WIDTH, HEIGHT)
    assert _cells(rows, "3") == {(x, y) for x in range(WIDTH) for y in range(HEIGHT // 2 + 1, HEIGHT)}


def test_no_points_has_no_fill():
    assert not _cells(chart_rows(_quote([], 100), WIDTH, HEIGHT), "3")


def test_one_point_fills_below_itself():
    rows = chart_rows(_quote([(11, 100)], 90), WIDTH, HEIGHT)  # column 11 is between the baseline's dots
    (line_cell,) = _cells(rows)
    assert _cells(rows, "3") == {(line_cell[0], y) for y in range(line_cell[1] + 1, HEIGHT)}
