import pytest

from matrix_apps.core.draw_commands import AppFrame, Icon, Text
from matrix_apps.core.marquee import NoDataMarquee, ScrollingRow
from matrix_apps.core.scroll import END_HOLD_SECONDS, SCROLL_SPEED, START_PAUSE_SECONDS

LONG = "NO EXAMPLE DATA X"  # 17 chars * 4 px = 68 px, wider than the 64 px strip
WIDE = "LEYTON ORIENT VS AFC WIMBLEDON"  # 30 chars * 4 px = 120 px
TRAVEL_SECONDS = (120 - 64) / SCROLL_SPEED  # 2.8
# The start pause, to the end, the end hold, back, the start pause, to the end, and the final end hold.
DURATION = 2 * START_PAUSE_SECONDS + 3 * TRAVEL_SECONDS + 2 * END_HOLD_SECONDS
SECOND_END = DURATION - END_HOLD_SECONDS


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
    assert _show(row, clock, WIDE, TRAVEL_SECONDS - 1).x == 64 - 120  # the last character at the right edge


def test_long_text_goes_back_to_its_start_and_then_to_its_end_again(clock):
    row = ScrollingRow(16, size="small", clock=clock)
    row.render(WIDE)
    first_end = START_PAUSE_SECONDS + TRAVEL_SECONDS
    clock.advance(first_end)
    assert row.render(WIDE).x == 64 - 120  # at the end for the first time
    clock.advance(END_HOLD_SECONDS + TRAVEL_SECONDS)
    assert row.render(WIDE).x == 0  # back at the start
    clock.advance(START_PAUSE_SECONDS + TRAVEL_SECONDS)
    assert row.render(WIDE).x == 64 - 120  # and at the end for the second time


def test_a_row_is_finished_only_after_the_end_has_been_on_screen_for_the_hold_the_second_time(clock):
    row = ScrollingRow(16, size="small", clock=clock)
    row.render(WIDE)
    assert row.finished() is False
    after_first_hold = START_PAUSE_SECONDS + TRAVEL_SECONDS + END_HOLD_SECONDS + 0.5
    _show(row, clock, WIDE, after_first_hold)
    assert row.finished() is False
    _show(row, clock, WIDE, SECOND_END - 0.5 - after_first_hold)  # on the second pass, just before the end
    assert row.finished() is False
    _show(row, clock, WIDE, 1.0)  # at the end for the second time
    assert row.finished() is False
    _show(row, clock, WIDE, END_HOLD_SECONDS)
    assert row.finished() is True


def test_the_end_hold_counts_from_when_the_end_was_drawn_not_from_when_it_was_reached(clock):
    # A slow board: frames 3 seconds apart. The end is reached between two frames, so it is only on screen
    # from the frame that draws it, and the row is not finished until it has been there for the hold.
    row = ScrollingRow(16, size="small", clock=clock)
    row.render(WIDE)
    clock.advance(SECOND_END - 1.0)  # on the second pass, one second before the end
    assert row.render(WIDE).x != 64 - 120
    clock.advance(2.0)  # the end was reached one second into this gap
    assert row.render(WIDE).x == 64 - 120
    assert row.finished() is False
    clock.advance(END_HOLD_SECONDS - 0.1)
    assert row.finished() is False
    clock.advance(0.2)
    assert row.finished() is True


def test_a_long_stall_mid_scroll_does_not_end_the_scroll_early_or_restart_it(clock):
    row = ScrollingRow(16, size="small", clock=clock)
    _show(row, clock, WIDE, 2.0)
    clock.advance(8.0)  # a blocking network fetch, which ends partway along the second pass
    assert row.finished() is False
    assert 64 - 120 < row.render(WIDE).x < 0  # carries on from where the clock has got to, not from the start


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
    for _ in range(12):
        clock.advance(0.5)
        marquee.render()
    assert marquee.finished() is True


def test_icon_passthrough_keeps_app_icon_during_no_data(clock):
    marquee = NoDataMarquee("NO DATA", clock=clock)
    icon = Icon(x=1, y=2, name="sun", color="#3cff5a")
    assert marquee.render(icon=icon).icon == icon


PASSWORD = "correct-horse-battery"  # 21 chars * 4 px = 84 px, wider than a 32 px half-panel viewport


def _half(clock):
    return ScrollingRow(25, color="#a0a0a0", size="small", clock=clock, width=32, windowed=True)


def test_a_windowed_row_that_fits_is_centered_in_its_own_width(clock):
    # "abcd" is 16 px, so in a 32 px viewport it starts at x = 8.
    assert _half(clock).render("abcd") == Text(x=8, y=25, text="abcd", color="#a0a0a0", size="small")


def test_a_windowed_row_starts_with_the_first_characters_that_fit(clock):
    row = _half(clock)
    assert row.render(PASSWORD) == Text(x=0, y=25, text="correct-", color="#a0a0a0", size="small")
    clock.advance(START_PAUSE_SECONDS - 0.1)
    assert row.render(PASSWORD).text == "correct-"


def test_a_windowed_row_scrolls_a_character_at_a_time_and_never_draws_outside_its_width(clock):
    row = _half(clock)
    seen = []
    for _ in range(120):
        text = row.render(PASSWORD)
        assert text.x == 0
        assert len(text.text) == 8  # 8 chars * 4 px = 32 px, the whole viewport and no more
        seen.append(text.text)
        clock.advance(0.1)
    assert seen[0] == "correct-"
    assert seen[-1] == PASSWORD[-8:]
    # Every window is a slice of the text, and it goes to the end, back to the start and to the end again.
    assert all(window in PASSWORD for window in seen)
    starts = [PASSWORD.index(window) for window in seen]
    assert starts[0] == 0 and max(starts) == len(PASSWORD) - 8 and starts[-1] == len(PASSWORD) - 8
    assert starts.index(max(starts)) < starts.index(0, 20)  # back at the start after the first arrival at the end


def test_a_windowed_row_ends_on_the_last_characters_and_then_finishes(clock):
    row = _half(clock)
    travel_seconds = (84 - 32) / SCROLL_SPEED
    row.render(PASSWORD)
    assert not row.finished()
    _show(row, clock, PASSWORD, 2 * START_PAUSE_SECONDS + 3 * travel_seconds + END_HOLD_SECONDS + 0.5)
    assert row.render(PASSWORD).text == PASSWORD[-8:]
    assert not row.finished()
    _show(row, clock, PASSWORD, END_HOLD_SECONDS + 0.5)
    assert row.finished()


def test_a_windowed_row_of_exactly_its_width_does_not_scroll(clock):
    row = _half(clock)
    assert row.render("12345678") == Text(x=0, y=25, text="12345678", color="#a0a0a0", size="small")
    assert row.finished()
