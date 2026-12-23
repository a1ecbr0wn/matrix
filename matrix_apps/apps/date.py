from ..core.clock import to_local
from ..core.draw_commands import AppFrame, Text, centered_x
from ..core.layout import MATRIX_WIDTH, ROW1_Y, ROW2_Y
from ..core.pixel_icons import centered_icon
from .base import App

DAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
MONTHS = (
    "JANUARY",
    "FEBRUARY",
    "MARCH",
    "APRIL",
    "MAY",
    "JUNE",
    "JULY",
    "AUGUST",
    "SEPTEMBER",
    "OCTOBER",
    "NOVEMBER",
    "DECEMBER",
)


def _row(text, y, color, size):
    """A row of text in the middle of the panel."""
    return Text(x=centered_x(text, size, MATRIX_WIDTH), y=y, text=text, color=color, size=size)


class DateApp(App):
    """Today's date in one timezone: the month over the day."""

    def __init__(self, tz):
        self.name = "date"
        self.tz = tz

    def update(self, now, session):
        """Nothing to fetch: the date comes from the clock."""

    def render(self, now):
        """A calendar icon, the month in small light grey and the day in large green."""
        today = to_local(now, self.tz)
        return AppFrame(
            icon=centered_icon("calendar", self.dot_color),
            rows=[
                _row(MONTHS[today.month - 1], ROW1_Y, "#a0a0a0", "small"),
                _row("%s %d" % (DAYS[today.weekday()], today.day), ROW2_Y, self.dot_color, "large"),
            ],
        )
