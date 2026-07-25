from ..core.draw_commands import Text
from ..core.time_format import format_hh_mm, weekday_abbreviation, colon_visible
from ..core.timezone import to_local
from .base import App


class LocalClockApp(App):
    """Fixed left-panel clock — always visible, never part of the cycle."""

    name = "local_clock"
    dot_color = None  # not part of the cycle, has no indicator dot

    def __init__(self, tz_name, label):
        self.tz_name = tz_name
        self.label = label
        self._time_text = "--:--"
        self._weekday_text = "---"

    def update(self, now, session):
        local_now = to_local(now, self.tz_name)
        self._time_text = format_hh_mm(local_now, colon_visible(local_now.second))
        self._weekday_text = weekday_abbreviation(local_now)

    def render(self, now):
        return [
            Text(x=2, y=1, text=self.label, color="#a0a0a0", size="small"),
            Text(x=2, y=10, text=self._time_text, color="#3cff5a", size="large"),
            Text(x=2, y=25, text=self._weekday_text, color="#1c8a30", size="small"),
        ]
