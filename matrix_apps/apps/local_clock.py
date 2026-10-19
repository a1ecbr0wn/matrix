from ..core.draw_commands import Text
from ..core.time_format import format_hh_mm, weekday_abbreviation, colon_visible
from ..core.timezone import to_local
from .base import App


class LocalClockApp(App):
    """Fixed top-left clock box (see core.layout) — always visible, never part
    of the cycle."""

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
        # Compressed into the 16px-tall clock box: small row at y=0 (5px),
        # large time row at y=7 (7px) ends at y=13, 2px clear of the strip.
        return [
            Text(x=2, y=0, text=self.label, color="#a0a0a0", size="small"),
            Text(x=18, y=0, text=self._weekday_text, color="#1c8a30", size="small"),
            Text(x=2, y=7, text=self._time_text, color="#3cff5a", size="large"),
        ]
