import pytest

from matrix_apps.core.draw_commands import AppFrame, Icon, Text
from matrix_apps.core.marquee import NoDataMarquee, ScrollingRow
from matrix_apps.core.scroll import END_HOLD_SECONDS, SCROLL_SPEED, START_PAUSE_SECONDS

LONG = "NO EXAMPLE DATA X"  # 17 chars * 4 px = 68 px, wider than the 64 px strip
WIDE = "LEYTON ORIENT VS AFC WIMBLEDON"  # 30 chars * 4 px = 120 px
TRAVEL_SECONDS = (120 - 64) / SCROLL_SPEED  # 2.8


class FakeClock:
    """Integer nanoseconds, as time.monotonic_ns."""

    def __init__(self):
        self.now = 100_000_000_000

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += round(seconds * 1e9)


@pytest.fixture
def clock():
    return FakeClock()


def _show(row, clock, text, seconds, step=0.5):
    """Draw the row every `step` seconds for `seconds`, as the main loop does, and return the last Text."""
    frame = row.render(text)
    for _ in range(round(seconds / step)):
        clock.advance(step)
        frame = row.render(text)
    return frame


def test_short_text_renders_statically_centered(clock):
    # "NO DATA" = 7 chars * 4px = 28px, fits the 64px strip — centered, no scrolling.
    marquee = NoDataMarquee("NO DATA", clock=clock)
    frames = []
    for _ in range(3):
        frames.append(marquee.render())
        clock.advance(5)
    assert frames == [AppFrame(icon=None, rows=[Text(x=18, y=16, text="NO DATA", color="#a0a0a0", size="small")])] * 3


def test_long_text_starts_at_the_left_edge_and_waits(clock):
    row = ScrollingRow(16, size="small", clock=clock)
    assert row.render(WIDE).x == 0
    clock.advance(START_PAUSE_SECONDS - 0.1)
    assert row.render(WIDE).x == 0


def test_long_text_scrolls_left_by_time_until_its_end_shows(clock):
    row = ScrollingRow(16, size="small", clock=clock)
    assert _show(row, clock, WIDE, START_PAUSE_SECONDS + 1).x == -SCROLL_SPEED
    assert _show(row, clock, WIDE, 10).x == 64 - 120  # the last character at the right edge


def test_a_row_is_finished_only_after_the_end_has_been_on_screen_for_the_hold(clock):
    row = ScrollingRow(16, size="small", clock=clock)
    row.render(WIDE)
    assert row.finished() is False
    _show(row, clock, WIDE, START_PAUSE_SECONDS + TRAVEL_SECONDS + END_HOLD_SECONDS - 0.5)
    assert row.finished() is False
    _show(row, clock, WIDE, 1.0)
    assert row.finished() is True


def test_the_end_hold_counts_from_when_the_end_was_drawn_not_from_when_it_was_reached(clock):
    # A slow board: frames 3 seconds apart. The end is reached between two frames, so it is only on screen
    # from the frame that draws it, and the row is not finished until it has been there for the hold.
    row = ScrollingRow(16, size="small", clock=clock)
    row.render(WIDE)
    clock.advance(2.0)
    assert row.render(WIDE).x != 64 - 120
    clock.advance(3.0)  # the end was reached 0.2 s into this gap
    assert row.render(WIDE).x == 64 - 120
    assert row.finished() is False
    clock.advance(END_HOLD_SECONDS - 0.1)
    assert row.finished() is False
    clock.advance(0.2)
    assert row.finished() is True


def test_a_long_stall_mid_scroll_does_not_end_the_scroll_early_or_restart_it(clock):
    row = ScrollingRow(16, size="small", clock=clock)
    _show(row, clock, WIDE, 2.0)
    clock.advance(8.0)  # a blocking network fetch
    assert row.finished() is False
    assert row.render(WIDE).x == 64 - 120  # carries on from where the clock has got to, not from the start


def test_a_row_that_fits_is_finished(clock):
    row = ScrollingRow(16, size="small", clock=clock)
    row.render("SHORT")
    assert row.finished() is True


def test_a_row_never_rendered_is_finished(clock):
    assert ScrollingRow(16, size="small", clock=clock).finished() is True


def test_a_change_of_text_starts_again_from_the_left_edge(clock):
    row = ScrollingRow(16, size="small", clock=clock)
    assert _show(row, clock, WIDE, START_PAUSE_SECONDS + 1).x != 0
    assert row.render(WIDE + " X").x == 0
    assert row.finished() is False


def test_reset_starts_again_from_the_left_edge_and_counts_as_finished_until_drawn(clock):
    row = ScrollingRow(16, size="small", clock=clock)
    _show(row, clock, WIDE, START_PAUSE_SECONDS + 1)
    row.reset()
    assert row.finished() is True
    assert row.render(WIDE).x == 0
    assert row.finished() is False


def test_frames_a_second_apart_do_not_restart_it(clock):
    row = ScrollingRow(16, size="small", clock=clock)
    assert _show(row, clock, WIDE, 4, step=1.0).x < 0  # a slow board draws about a frame a second


def test_the_no_data_marquee_exposes_its_rows_finished_state(clock):
    marquee = NoDataMarquee(LONG, clock=clock)
    assert marquee.finished() is True  # never rendered
    marquee.render()
    assert marquee.finished() is False
    for _ in range(8):
        clock.advance(0.5)
        marquee.render()
    assert marquee.finished() is True


def test_icon_passthrough_keeps_app_icon_during_no_data(clock):
    marquee = NoDataMarquee("NO DATA", clock=clock)
    icon = Icon(x=1, y=2, name="sun", color="#3cff5a")
    assert marquee.render(icon=icon).icon == icon
