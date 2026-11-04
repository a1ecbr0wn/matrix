from ..core.clock import timedelta
from ..core.draw_commands import AppFrame, Text, centered_x
from ..core.http import build_url
from ..core.layout import MATRIX_WIDTH, ROW1_Y, ROW2_Y
from ..core.marquee import NoDataMarquee
from ..core.pixel_icons import centered_icon
from .base import App

REFRESH_INTERVAL = timedelta(seconds=30)
NO_DATA_TEXT = "NO BUS DATA"


class BusApp(App):
    """TfL bus arrivals for one line at a configured stop — the two soonest."""

    dot_color = "#3cff5a"

    def __init__(self, api_key, stop_id, line):
        self.name = "bus_%s_%s" % (stop_id, line)
        self.api_key = api_key
        self.stop_id = stop_id
        self.line = line
        self.arrivals = []
        self._last_fetch = None
        self._no_data = NoDataMarquee(NO_DATA_TEXT)

    def update(self, now, session):
        if session is None:
            return
        if self._last_fetch is not None and now - self._last_fetch < REFRESH_INTERVAL:
            return
        self._last_fetch = now
        try:
            response = session.get(
                build_url(
                    "https://api.tfl.gov.uk/Line/%s/Arrivals/%s" % (self.line, self.stop_id), {"app_key": self.api_key}
                )
            )
            try:
                predictions = response.json()
            finally:
                response.close()
            soonest = sorted(predictions, key=lambda p: p["timeToStation"])[:2]
            self.arrivals = [(p["lineName"], round(p["timeToStation"] / 60)) for p in soonest]
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            # Network/API hiccup on a home LAN device — keep showing the last
            # known arrivals (or the "no data" marquee) rather than crash the
            # render loop; retried next refresh interval.
            pass

    def render(self, now):
        # London-bus red, unlike the other apps' shared green.
        icon = centered_icon("bus", "#e1251b")
        if not self.arrivals:
            return self._no_data.render(icon=icon)
        # House row pattern: the soonest arrival is the big green answer at
        # the bottom; the one after it is the small muted context above.
        rows = []
        if len(self.arrivals) > 1:
            route, minutes = self.arrivals[1]
            text = "THEN %s %dM" % (route, minutes)
            rows.append(Text(x=centered_x(text, "small", MATRIX_WIDTH), y=ROW1_Y, text=text, color="#a0a0a0", size="small"))
        route, minutes = self.arrivals[0]
        text = "%s %dM" % (route, minutes)
        rows.append(Text(x=centered_x(text, "large", MATRIX_WIDTH), y=ROW2_Y, text=text, color="#3cff5a", size="large"))
        return AppFrame(icon=icon, rows=rows)
