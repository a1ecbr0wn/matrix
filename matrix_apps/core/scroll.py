import time

# A row wider than its viewport shows its start, waits, scrolls until its end is in view, and holds there.
START_PAUSE_SECONDS = 1.0
SCROLL_SPEED = 20  # pixels a second, by the clock, so a slow frame rate makes the scroll jerky, not slow
END_HOLD_SECONDS = 1.0


class ScrollState:
    """Where a text label wider than its viewport is, by the time since the scroll started.

    The text starts at offset 0 (its first character at the viewport's left edge) for start_pause seconds,
    scrolls left at speed pixels a second until its last character is at the viewport's right edge, which is
    offset viewport_width - text_width, and stays for end_hold seconds. finished() is true after that, and at
    once for text that fits. clock is a function returning integer nanoseconds, time.monotonic_ns by default:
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

    @property
    def offset(self):
        """The x of the text's left edge in the viewport: 0, down to viewport_width - text_width."""
        if not self.needs_scroll():
            return 0
        moving = self._elapsed() - self.start_pause
        return -int(min(max(moving, 0) * self.speed, self._travel()))

    def finished(self):
        """Whether the whole text has been shown and held; true at once when it fits."""
        if not self.needs_scroll():
            return True
        return self._elapsed() >= self.start_pause + self._travel() / self.speed + self.end_hold

    def at_end(self):
        """Whether the text's last character is at the viewport's right edge (false for text that fits)."""
        return self.needs_scroll() and self.offset == -self._travel()
