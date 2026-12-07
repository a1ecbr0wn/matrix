import time

from .draw_commands import CHAR_ADVANCE, AppFrame, Text, centered_x, text_pixel_width
from .layout import MATRIX_WIDTH, ROW1_Y
from .scroll import END_HOLD_SECONDS, ScrollState


class ScrollingRow:
    """One bottom-strip row (see core.layout): text narrow enough to fit is
    drawn centered, anything wider starts at the left edge, pauses, scrolls
    until its end is in view, holds, scrolls back to the start, pauses, scrolls
    to the end again and holds there (see core.scroll).

    Keeps its own scroll between frames, starting again whenever the text
    changes or reset() is called (the cycler calls it when the row's app
    leaves the screen) — so callers can just hand it the current string each
    render(). finished() says whether the whole sequence has been shown: it
    counts the final end hold from when the end was first drawn the second
    time, so a slow frame rate cannot skip it. clock returns integer nanoseconds, as for ScrollState."""

    def __init__(
        self,
        y,
        color="#3cff5a",
        size="large",
        clock=time.monotonic_ns,
        width=MATRIX_WIDTH,
        windowed=False,
    ):
        """A row at y whose viewport is `width` pixels wide from the panel's left edge (the whole panel by default).

        color is a "#rrggbb" string, size is "small" or "large", and clock is as for ScrollState.

        With windowed=True the row never draws outside its viewport: wide text scrolls a whole character at a
        time, and each frame draws only the characters that fit, so it can sit beside a picture without being
        clipped. width should then be a multiple of the size's character advance.
        """
        self.y = y
        self.color = color
        self.size = size
        self.width = width
        self.windowed = windowed
        self._clock = clock
        self.reset()

    def reset(self):
        """Forget the scroll: the next render starts from the beginning, and the row counts as finished."""
        self._text = None
        self._scroll = None
        self._end_drawn = None  # when the end of the text was first drawn the second time

    def render(self, text):
        """Return the Text command for text this frame, advancing the scroll by the clock.

        A change of text starts a new scroll. The first frame that draws the end of the text for the second time
        records the time, which finished() uses for the end hold. A windowed row that scrolls returns only the
        characters inside its viewport, at x=0.
        """
        if text != self._text:
            self._text = text
            self._scroll = ScrollState(text_pixel_width(text, self.size), self.width, clock=self._clock)
            self._end_drawn = None
        if self._scroll.needs_scroll():
            x = self._scroll.offset
            if self._end_drawn is None and self._scroll.at_end():
                self._end_drawn = self._clock()
            if self.windowed:
                advance = CHAR_ADVANCE[self.size]
                first = -x // advance
                text = text[first : first + self.width // advance]
                x = 0
        else:
            x = centered_x(text, self.size, self.width)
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
        """Set up the placeholder `text` as a ScrollingRow at y, with the given color, size and clock."""
        self.text = text
        self.row = ScrollingRow(y, color, size, clock=clock)

    def render(self, icon=None):
        """Return an AppFrame holding the placeholder row, and icon (None for no icon) in the icon area."""
        return AppFrame(icon=icon, rows=[self.row.render(self.text)])

    def finished(self):
        """Whether the placeholder text has finished scrolling (see ScrollingRow.finished)."""
        return self.row.finished()
