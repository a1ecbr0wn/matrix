from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

import pytest

from matrix_apps.apps.claude_usage import CLAUDE_COLOR, ClaudeUsageApp
from matrix_apps.core.app_registry import build_app
from matrix_apps.core.claude_bars import BAR_WIDTH, bar_color, bars_grid, line_texts
from matrix_apps.core.draw_commands import Grid, Icon, Text
from matrix_apps.core.layout import MATRIX_HEIGHT, MATRIX_WIDTH
from matrix_apps.core.pixel_icons import icon_size
from matrix_apps.simulator.test_data import CLAUDE_USAGE, send_claude_usage

NOW = datetime(2026, 12, 22, 14, 35, tzinfo=dt_timezone.utc)
ICON = Icon(x=7, y=3, name="claude", color=CLAUDE_COLOR)
GREEN, AMBER, RED = "#1aff12", "#ffb000", "#ff3030"


def _app(five_hour, seven_day):
    app = ClaudeUsageApp()
    app.set_usage(five_hour, seven_day, NOW)
    return app


def _shown(frame):
    """The texts at the right of the two lines."""
    return [row.text for row in frame.rows if isinstance(row, Text)][1::2]


def _grid(frame):
    grids = [row for row in frame.rows if isinstance(row, Grid)]
    assert len(grids) == 1  # the hardware renderer keeps one Grid tile a frame
    return grids[0]


def test_the_app_is_built_from_an_entry_with_no_settings():
    assert isinstance(build_app({"type": "claude_usage"}, {}), ClaudeUsageApp)


def test_a_frame_has_the_icon_both_lines_and_the_bars():
    frame = _app(23, 100).render(NOW)
    assert frame.icon == ICON and not frame.fullscreen
    assert frame.rows[:4] == [
        Text(x=0, y=16, text="5h", color="#a0a0a0", size="large"),
        Text(x=47, y=16, text="23%", color="#ffffff", size="large"),
        Text(x=0, y=24, text="7d", color="#a0a0a0", size="large"),
        Text(x=41, y=24, text="100%", color="#ffffff", size="large"),
    ]
    assert _grid(frame)[:2] == (14, 17)


@pytest.mark.parametrize(
    ("percent", "filled"), [(None, 0), (0, 0), (1, 0), (2, 1), (50, 13), (99, 25), (100, 25), (101, 25), (999, 25)]
)
def test_a_bar_is_filled_in_proportion(percent, filled):
    rows = bars_grid(percent, None).rows
    assert rows[2] == "2" * filled + "1" * (BAR_WIDTH - filled)
    assert rows[10] == "1" * BAR_WIDTH


def test_the_bars_are_two_rounded_shapes_with_a_gap():
    rows = bars_grid(100, 100).rows
    end, middle = "0" + "%s" * 23 + "0", "%s" * 25
    bar = [end, middle, middle, middle, end]
    assert rows == [row % (("2",) * row.count("%s")) for row in bar] + ["0" * 25] * 3 + [
        row % (("3",) * row.count("%s")) for row in bar
    ]


@pytest.mark.parametrize(
    ("percent", "color"), [(0, GREEN), (69, GREEN), (70, AMBER), (89, AMBER), (90, RED), (100, RED), (None, GREEN)]
)
def test_the_colour_changes_at_70_and_90(percent, color):
    assert bar_color(percent) == color
    assert bars_grid(percent, 0).colors == [None, "#0f3d18", color, GREEN]
    assert bars_grid(0, percent).colors == [None, "#0f3d18", GREEN, color]


@pytest.mark.parametrize("percent", [0, 23, 100, 999])
def test_everything_is_on_the_panel_and_the_percentage_clears_the_bar(percent):
    grid = bars_grid(percent, percent)
    assert grid.x + BAR_WIDTH <= line_texts(24, "7d", percent)[1].x
    assert grid.y + len(grid.rows) <= MATRIX_HEIGHT
    # The last column of a character is blank, and may fall off the panel.
    assert all(text.x + len(text.text) * 6 - 1 <= MATRIX_WIDTH for text in line_texts(24, "7d", percent))
    width, height = icon_size("claude")
    assert (width, height) == (17, 10)


def test_a_limit_with_no_value_shows_dashes_beside_the_other():
    frame = _app(None, 41).render(NOW)
    assert _shown(frame) == ["--", "41%"]
    assert "2" not in "".join(_grid(frame).rows)


def test_numbers_over_30_minutes_old_show_dashes_until_new_ones_come():
    app = _app(23, 41)
    assert _shown(app.render(NOW + timedelta(minutes=30))) == ["23%", "41%"]
    late = NOW + timedelta(minutes=30, seconds=1)
    frame = app.render(late)
    assert _shown(frame) == ["--", "--"]
    assert set("".join(_grid(frame).rows)) == {"0", "1"}
    app.set_usage(24, 42, late)
    assert _shown(app.render(late)) == ["24%", "42%"]


def test_the_marquee_shows_until_there_has_been_a_value():
    app = ClaudeUsageApp()
    app.update(NOW, None)
    for _ in range(2):
        frame = app.render(NOW)
        assert frame.icon == ICON and [row.text for row in frame.rows] == ["NO CLAUDE DATA"]
        app.set_usage(None, None, NOW)
    app.set_usage(5, None, NOW)
    app.set_usage(None, None, NOW)
    assert _shown(app.render(NOW)) == ["--", "--"]


def test_an_unchanged_grid_is_reused():
    app = _app(23, 41)
    first = _grid(app.render(NOW))
    app.set_usage(23, 41, NOW + timedelta(minutes=5))
    assert _grid(app.render(NOW + timedelta(minutes=5))) is first
    app.set_usage(24, 41, NOW + timedelta(minutes=10))
    assert _grid(app.render(NOW + timedelta(minutes=10))) is not first


def test_the_simulator_sends_a_different_pair_each_minute():
    app, other = ClaudeUsageApp(), object()
    seen = []
    for minute in range(len(CLAUDE_USAGE)):
        now = NOW.replace(minute=minute)
        send_claude_usage([other, app], now)
        seen.append(_shown(app.render(now)))
    assert seen == [["23%", "41%"], ["78%", "100%"], ["95%", "--"]]
