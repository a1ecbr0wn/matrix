import time

# A row wider than its viewport shows its start, waits, scrolls until its end is in view, holds there, scrolls back
# to its start, waits, scrolls to its end again and holds there.
START_PAUSE_SECONDS = 1.0
SCROLL_SPEED = 20  # pixels a second, by the clock, so a slow frame rate makes the scroll jerky, not slow
END_HOLD_SECONDS = 1.0


class ScrollState:
    """Where a text label wider than its viewport is, by the time since the scroll started.

    The scroll has seven phases. The text starts at offset 0 (its first character at the viewport's left edge)
    and waits start_pause seconds. It scrolls left at speed pixels a second until its last character is at the
    viewport's right edge, which is offset viewport_width - text_width, and waits end_hold seconds. It scrolls
    back at the same speed to offset 0 and waits start_pause seconds. It scrolls to the end a second time and
    waits end_hold seconds. finished() is true after that, and at once for text that fits. clock is a function
    returning integer nanoseconds, time.monotonic_ns by default:
    CircuitPython's float time.monotonic() loses resolution as the uptime grows, so only the difference of two
    integers is turned into seconds.
    """

    def __init__(
        self,
        text_width,
        viewport_width,
        speed=SCROLL_SPEED,
        start_pause=START_PAUSE_SECONDS,
        end_hold=END_HOLD_SECONDS,
        clock=time.monotonic_ns,
    ):
        """Start a scroll of a text_width-pixel label in a viewport_width-pixel viewport, beginning now.

        speed is in pixels a second, and start_pause and end_hold are in seconds. clock is as for the class.
        """
        self.text_width = text_width
        self.viewport_width = viewport_width
        self.speed = speed
        self.start_pause = start_pause
        self.end_hold = end_hold
        self._clock = clock
        self._started = clock()

    def needs_scroll(self):
        """Whether the text is wider than the viewport, so that it scrolls at all."""
        return self.text_width > self.viewport_width

    def restart(self):
        """Begin again from the start pause."""
        self._started = self._clock()

    def _elapsed(self):
        """Seconds since the scroll started, from the difference of two clock readings in nanoseconds."""
        return (self._clock() - self._started) / 1e9

    def _travel(self):
        """Pixels the text moves: text_width - viewport_width."""
        return self.text_width - self.viewport_width

    def _leg_seconds(self):
        """Seconds one trip from the start to the end, or back, takes."""
        return self._travel() / self.speed

    def _final_arrival(self):
        """Seconds from the start to the second arrival at the end: the start pause, a trip to the end, the end hold,
        a trip back, the start pause, and a trip to the end."""
        return 2 * self.start_pause + 3 * self._leg_seconds() + self.end_hold

    @property
    def offset(self):
        """The x of the text's left edge in the viewport: 0 at the start, down to viewport_width - text_width at
        the end, back to 0 on the way back, and down to the end again on the second trip."""
        if not self.needs_scroll():
            return 0
        elapsed = self._elapsed()
        leg = self._leg_seconds()
        first_end = self.start_pause + leg
        back_from = first_end + self.end_hold
        back_at_start = back_from + leg
        second_from = back_at_start + self.start_pause
        if elapsed < self.start_pause:
            moved = 0
        elif elapsed < first_end:
            moved = (elapsed - self.start_pause) * self.speed
        elif elapsed < back_from:
            moved = self._travel()
        elif elapsed < back_at_start:
            moved = self._travel() - (elapsed - back_from) * self.speed
        elif elapsed < second_from:
            moved = 0
        else:
            moved = min((elapsed - second_from) * self.speed, self._travel())
        return -int(moved)

    def finished(self):
        """Whether the text has gone to the end, back and to the end again, and been held there; true at once when
        it fits."""
        if not self.needs_scroll():
            return True
        return self._elapsed() >= self._final_arrival() + self.end_hold

    def at_end(self):
        """Whether the text's last character is at the viewport's right edge for the second time, from the second
        arrival on (false for text that fits, and during the first arrival and hold at the end)."""
        return self.needs_scroll() and self._elapsed() >= self._final_arrival()
