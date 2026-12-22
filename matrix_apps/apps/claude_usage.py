from ..core.claude_bars import bars_grid, line_texts
from ..core.clock import timedelta
from ..core.draw_commands import AppFrame
from ..core.layout import ROW1_Y, ROW2_Y
from ..core.marquee import NoDataMarquee
from ..core.pixel_icons import centered_icon
from .base import App

NO_DATA_TEXT = "NO CLAUDE DATA"
CLAUDE_COLOR = "#d97757"
# matrixctl sends the numbers every five minutes; after this long without any they no longer say what is used now.
STALE_AFTER = timedelta(minutes=30)


class ClaudeUsageApp(App):
    """How much of a Claude subscription's 5-hour and 7-day limits is used, as two bars in the bottom half.

    The app fetches nothing: the numbers are sent to the control API by `matrixctl claude-usage`, and reach the app
    through set_usage. They are kept in memory only.
    """

    name = "claude_usage"
    dot_color = CLAUDE_COLOR

    def __init__(self):
        self._usage = (None, None)
        self._updated = None
        self._has_had_value = False
        self._grid = None
        self._grid_usage = None
        self._no_data = NoDataMarquee(NO_DATA_TEXT)
        self.scroll_rows = (self._no_data.row,)

    def set_usage(self, five_hour, seven_day, now):
        """Replace both percentages, each a whole number or None for a limit with no value, as sent at `now`."""
        self._usage = (five_hour, seven_day)
        self._updated = now
        if five_hour is not None or seven_day is not None:
            self._has_had_value = True

    def update(self, now, session):
        """Nothing to fetch: see set_usage."""

    def render(self, now):
        """The no-data marquee until there has been a value, then the two lines. A limit with no value shows dashes, and
        so do both when the last values were sent more than STALE_AFTER ago."""
        icon = centered_icon("claude", CLAUDE_COLOR)
        if not self._has_had_value:
            return self._no_data.render(icon=icon)
        usage = self._usage if now - self._updated <= STALE_AFTER else (None, None)
        if self._grid is None or usage != self._grid_usage:
            self._grid = bars_grid(usage[0], usage[1])
            self._grid_usage = usage
        rows = line_texts(ROW1_Y, "5h", usage[0]) + line_texts(ROW2_Y, "7d", usage[1])
        return AppFrame(icon=icon, rows=rows + [self._grid])
