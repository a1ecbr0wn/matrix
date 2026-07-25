from ..core.draw_commands import Text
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
        return [
            Text(x=2, y=4, text=self.label, color="#a0a0a0", size="small"),
            Text(x=2, y=14, text=self._time_text, color="#3cff5a", size="large"),
        ]
