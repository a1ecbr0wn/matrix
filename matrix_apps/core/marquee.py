import time

from .draw_commands import AppFrame, Text, centered_x, text_pixel_width
from .layout import MATRIX_WIDTH, ROW1_Y
from .scroll import END_HOLD_SECONDS, ScrollState


class ScrollingRow:
    """One bottom-strip row (see core.layout): text narrow enough to fit is
    drawn centered, anything wider starts at the left edge, pauses, scrolls
    until its end is in view and holds there (see core.scroll).

    Keeps its own scroll between frames, starting again whenever the text
    changes or reset() is called (the cycler calls it when the row's app
    leaves the screen) — so callers can just hand it the current string each
    render(). finished() says whether the whole text has been shown: it
    counts the end hold from when the end was first drawn, so a slow frame
    rate cannot skip it. clock returns integer nanoseconds, as for ScrollState."""

    def __init__(self, y, color="#3cff5a", size="large", clock=time.monotonic_ns):
        self.y = y
        self.color = color
        self.size = size
        self._clock = clock
        self.reset()

    def reset(self):
        """Forget the scroll: the next render starts from the beginning, and the row counts as finished."""
        self._text = None
        self._scroll = None
        self._end_drawn = None  # when the end of the text was first drawn

    def render(self, text):
        if text != self._text:
            self._text = text
            self._scroll = ScrollState(text_pixel_width(text, self.size), MATRIX_WIDTH, clock=self._clock)
            self._end_drawn = None
        if self._scroll.needs_scroll():
            x = self._scroll.offset
            if self._end_drawn is None and self._scroll.at_end():
                self._end_drawn = self._clock()
        else:
            x = centered_x(text, self.size, MATRIX_WIDTH)
        return Text(x=x, y=self.y, text=text, color=self.color, size=self.size)

    def finished(self):
        """True when the end of the text has been on screen for the end hold, the text fits, or nothing is shown."""
        if self._scroll is None or not self._scroll.needs_scroll():
            return True
        return self._end_drawn is not None and (self._clock() - self._end_drawn) / 1e9 >= END_HOLD_SECONDS


class NoDataMarquee:
    """Placeholder row shown while a cycling app has no data yet. render()
    returns a complete AppFrame; apps that want to keep their icon visible
    while data is missing pass it via the icon parameter."""

    def __init__(self, text, y=ROW1_Y, color="#a0a0a0", size="small", clock=time.monotonic_ns):
        self.text = text
        self.row = ScrollingRow(y, color, size, clock=clock)

    def render(self, icon=None):
        return AppFrame(icon=icon, rows=[self.row.render(self.text)])

    def finished(self):
        return self.row.finished()
