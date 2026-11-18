import pytest

from matrix_apps.core.scroll import (
    END_HOLD_SECONDS,
    SCROLL_SPEED,
    START_PAUSE_SECONDS,
    ScrollState,
)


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


def _state(clock, text_width=120, viewport_width=64):
    return ScrollState(text_width, viewport_width, clock=clock)


def test_the_defaults_are_a_one_second_pause_twenty_pixels_a_second_and_a_one_second_hold():
    assert (START_PAUSE_SECONDS, SCROLL_SPEED, END_HOLD_SECONDS) == (1.0, 20, 1.0)


def test_no_scroll_needed_when_text_fits(clock):
    assert _state(clock, text_width=20, viewport_width=32).needs_scroll() is False


def test_scroll_needed_when_text_overflows(clock):
    assert _state(clock, text_width=64, viewport_width=32).needs_scroll() is True


def test_the_text_starts_at_the_left_edge_and_waits_for_the_start_pause(clock):
    state = _state(clock)
    assert state.offset == 0
    clock.advance(START_PAUSE_SECONDS - 0.01)
    assert state.offset == 0


def test_after_the_pause_it_moves_left_at_the_speed_whatever_the_frame_rate(clock):
    state = _state(clock)
    clock.advance(START_PAUSE_SECONDS + 1)
    assert state.offset == -SCROLL_SPEED  # after one second of scrolling, however few frames asked
    clock.advance(0.5)
    assert state.offset == -SCROLL_SPEED * 1.5


def test_it_stops_when_the_last_character_is_at_the_right_edge(clock):
    state = _state(clock, text_width=120, viewport_width=64)
    clock.advance(START_PAUSE_SECONDS + 100)
    assert state.offset == 64 - 120


def test_it_is_not_finished_until_the_end_hold_has_passed(clock):
    state = _state(clock, text_width=120, viewport_width=64)
    travel_seconds = (120 - 64) / SCROLL_SPEED  # 2.8
    clock.advance(START_PAUSE_SECONDS + travel_seconds - 0.1)
    assert state.finished() is False
    clock.advance(0.2)  # the end is on screen, the hold starts
    assert state.offset == 64 - 120
    assert state.finished() is False
    clock.advance(END_HOLD_SECONDS - 0.4)
    assert state.finished() is False
    clock.advance(0.5)
    assert state.finished() is True


def test_text_that_fits_is_finished_at_once_and_never_moves(clock):
    state = _state(clock, text_width=20, viewport_width=32)
    assert state.finished() is True
    clock.advance(50)
    assert state.offset == 0


def test_restart_begins_again_from_the_start(clock):
    state = _state(clock)
    clock.advance(10)
    assert state.finished() is True
    state.restart()
    assert state.offset == 0
    assert state.finished() is False


def test_at_end_is_true_only_once_the_last_character_is_at_the_right_edge(clock):
    state = _state(clock, text_width=120, viewport_width=64)
    assert state.at_end() is False
    clock.advance(START_PAUSE_SECONDS + (120 - 64) / SCROLL_SPEED - 0.1)
    assert state.at_end() is False
    clock.advance(0.2)
    assert state.at_end() is True


def test_text_that_fits_is_never_at_the_end(clock):
    assert _state(clock, text_width=20, viewport_width=32).at_end() is False
