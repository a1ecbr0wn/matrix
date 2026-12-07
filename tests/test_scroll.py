import pytest

from matrix_apps.core.scroll import (
    END_HOLD_SECONDS,
    SCROLL_SPEED,
    START_PAUSE_SECONDS,
    ScrollState,
)

START = 100_000_000_000
TRAVEL = 120 - 64
TRAVEL_SECONDS = TRAVEL / SCROLL_SPEED  # 2.8

# The times, from the start, at which each phase of a scroll begins: the start pause, to the end, the end hold,
# back to the start, the start pause again, to the end a second time, and the final end hold.
FIRST_END = START_PAUSE_SECONDS + TRAVEL_SECONDS
BACK_FROM = FIRST_END + END_HOLD_SECONDS
BACK_AT_START = BACK_FROM + TRAVEL_SECONDS
SECOND_PASS_FROM = BACK_AT_START + START_PAUSE_SECONDS
SECOND_END = SECOND_PASS_FROM + TRAVEL_SECONDS
DURATION = SECOND_END + END_HOLD_SECONDS


class FakeClock:
    """Integer nanoseconds, as time.monotonic_ns."""

    def __init__(self):
        self.now = START

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += round(seconds * 1e9)

    def at(self, seconds):
        """Jump to this many seconds after the start."""
        self.now = START + round(seconds * 1e9)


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


def test_it_reaches_the_last_character_at_the_right_edge_and_holds_there(clock):
    state = _state(clock)
    clock.at(FIRST_END)
    assert state.offset == -TRAVEL
    clock.at(BACK_FROM - 0.01)
    assert state.offset == -TRAVEL


def test_it_scrolls_back_to_the_start_at_the_same_speed(clock):
    state = _state(clock)
    clock.at(BACK_FROM + 1)
    assert state.offset == -(TRAVEL - SCROLL_SPEED)  # one second back
    clock.at(BACK_AT_START)
    assert state.offset == 0


def test_it_waits_at_the_start_again_before_the_second_pass(clock):
    state = _state(clock)
    clock.at(SECOND_PASS_FROM - 0.01)
    assert state.offset == 0
    clock.at(SECOND_PASS_FROM + 1)  # one second into the second pass
    assert state.offset == -SCROLL_SPEED


def test_it_ends_at_the_end_after_the_second_pass_and_stays_there(clock):
    state = _state(clock)
    clock.at(SECOND_END)
    assert state.offset == -TRAVEL
    clock.at(DURATION + 100)
    assert state.offset == -TRAVEL


def test_it_is_not_finished_until_the_second_end_hold_has_passed(clock):
    state = _state(clock)
    clock.at(BACK_FROM + 0.5)  # the first end hold is over
    assert state.finished() is False
    clock.at(SECOND_PASS_FROM + 1)
    assert state.finished() is False
    clock.at(SECOND_END)  # at the end for the second time, and the hold starts
    assert state.offset == -TRAVEL
    assert state.finished() is False
    clock.at(DURATION - 0.01)
    assert state.finished() is False
    clock.at(DURATION)
    assert state.finished() is True


def test_text_that_fits_is_finished_at_once_and_never_moves(clock):
    state = _state(clock, text_width=20, viewport_width=32)
    assert state.finished() is True
    clock.advance(50)
    assert state.offset == 0


def test_restart_begins_again_from_the_start(clock):
    state = _state(clock)
    clock.advance(30)
    assert state.finished() is True
    state.restart()
    assert state.offset == 0
    assert state.finished() is False


def test_at_end_is_true_only_for_the_second_arrival_at_the_end(clock):
    state = _state(clock)
    assert state.at_end() is False
    clock.at(FIRST_END)  # the first arrival at the end does not count
    assert state.offset == -TRAVEL
    assert state.at_end() is False
    clock.at(BACK_AT_START)
    assert state.at_end() is False
    clock.at(SECOND_END - 0.1)
    assert state.at_end() is False
    clock.at(SECOND_END)
    assert state.at_end() is True
    clock.at(DURATION + 10)
    assert state.at_end() is True


def test_text_that_fits_is_never_at_the_end(clock):
    assert _state(clock, text_width=20, viewport_width=32).at_end() is False
