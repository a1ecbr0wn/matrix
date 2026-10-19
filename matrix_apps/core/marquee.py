from .draw_commands import AppFrame, Text, centered_x, text_pixel_width
from .layout import MATRIX_WIDTH, ROW1_Y
from .scroll import ScrollState


class ScrollingRow:
    """One bottom-strip row (see core.layout): text narrow enough to fit is
    drawn centered, anything wider scrolls across the full display width.

    Keeps its own scroll position between frames, restarting whenever the text
    changes — so callers can just hand it the current string each render()."""

    def __init__(self, y, color="#3cff5a", size="large"):
        self.y = y
        self.color = color
        self.size = size
        self._text = None
        self._scroll = None

    def render(self, text):
        if text != self._text:
            self._text = text
            self._scroll = ScrollState(text_pixel_width(text, self.size), MATRIX_WIDTH)
        if self._scroll.needs_scroll():
            x = self._scroll.offset
        else:
            x = centered_x(text, self.size, MATRIX_WIDTH)
        self._scroll.advance()
        return Text(x=x, y=self.y, text=text, color=self.color, size=self.size)


class NoDataMarquee:
    """Placeholder row shown while a cycling app has no data yet. render()
    returns a complete AppFrame; apps that want to keep their icon visible
    while data is missing pass it via the icon parameter."""

    def __init__(self, text, y=ROW1_Y, color="#a0a0a0", size="small"):
        self.text = text
        self._row = ScrollingRow(y, color, size)

    def render(self, icon=None):
        return AppFrame(icon=icon, rows=[self._row.render(self.text)])
