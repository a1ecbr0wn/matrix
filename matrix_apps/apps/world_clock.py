from ..core.draw_commands import AppFrame, Text, centered_x
from ..core.layout import ICON_AREA_WIDTH, ICON_AREA_HEIGHT, MATRIX_WIDTH, ROW1_Y
from ..core.time_format import format_hh_mm, colon_visible
from ..core.timezone import to_local
from .base import App


class WorldClockApp(App):
    """One world_clock cycle entry — any number of instances may be configured."""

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
        # The icon slot holds the city label as a short Text (the "icon or
        # short label, app's choice" case) rather than pixel art — centered
        # in the slot like the pixel-art logos are.
        label_y = (ICON_AREA_HEIGHT - 5) // 2  # small font is 5px tall
        return AppFrame(
            icon=Text(x=centered_x(self.label, "small", ICON_AREA_WIDTH), y=label_y, text=self.label, color="#a0a0a0", size="small"),
            rows=[
                Text(x=centered_x(self._time_text, "large", MATRIX_WIDTH), y=ROW1_Y, text=self._time_text, color="#3cff5a", size="large")
            ],
        )
