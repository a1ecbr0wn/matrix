from ..core.clock import to_local
from ..core.draw_commands import AppFrame, Text, centered_x
from ..core.layout import MATRIX_WIDTH, ROW1_Y, ROW2_Y
from ..core.pixel_icons import centered_icon
from ..core.time_format import colon_visible, format_hh_mm
from .base import App

# The label's light grey, the same as the small row of the football and countdown apps.
LABEL_COLOR = "#a0a0a0"


class WorldClockApp(App):
    """One world_clock app entry — any number of instances may be configured."""

    dot_color = "#3cff5a"

    def __init__(self, tz_name, label):
        self.name = "world_clock_%s" % label
        self.tz_name = tz_name
        self.label = label
        self._time_text = "--:--"

    def update(self, now, session):
        local_now = to_local(now, self.tz_name)
        self._time_text = format_hh_mm(local_now, colon_visible(local_now.second))

    def render(self, now):
        """A clock icon top right, the label in small light grey and the time large in green below it."""
        return AppFrame(
            icon=centered_icon("clock", self.dot_color),
            rows=[
                Text(
                    x=centered_x(self.label, "small", MATRIX_WIDTH),
                    y=ROW1_Y,
                    text=self.label,
                    color=LABEL_COLOR,
                    size="small",
                ),
                Text(
                    x=centered_x(self._time_text, "large", MATRIX_WIDTH),
                    y=ROW2_Y,
                    text=self._time_text,
                    color=self.dot_color,
                    size="large",
                ),
            ],
        )
