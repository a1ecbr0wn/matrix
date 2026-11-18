from ..core.clock import timedelta
from ..core.draw_commands import AppFrame, Text, centered_x, text_pixel_width
from ..core.http import build_url
from ..core.layout import MATRIX_WIDTH, ROW1_Y, ROW2_Y
from ..core.log import FetchReport
from ..core.marquee import NoDataMarquee
from ..core.pixel_icons import centered_icon
from .base import App

REFRESH_INTERVAL = timedelta(seconds=30)
NO_DATA_TEXT = "NO BUS DATA"


def _route_label(prediction):
    """The line name, followed by the direction of travel in brackets, e.g. "493(N)".

    The direction is the nearest of N, E, S and W to the prediction's compass bearing in degrees. A missing
    or non-numeric bearing leaves just the line name.
    """
    line = prediction["lineName"]
    try:
        degrees = int(prediction.get("bearing"))
    except (TypeError, ValueError):
        return line
    return "%s(%s)" % (line, "NESW"[((degrees + 45) // 90) % 4])


class BusApp(App):
    """TfL bus arrivals for one line at a configured stop — the four soonest."""

    dot_color = "#3cff5a"

    def __init__(self, api_key, stop_id, line):
        self.name = "bus_%s_%s" % (stop_id, line)
        self.api_key = api_key
        self.stop_id = stop_id
        self.line = line
        self.arrivals = []
        self._last_fetch = None
        self._report = FetchReport(self.name)
        self._no_data = NoDataMarquee(NO_DATA_TEXT)
        self.scroll_rows = (self._no_data.row,)

    def update(self, now, session):
        """Fetch arrivals at most once per REFRESH_INTERVAL. A non-200 response keeps the previous arrivals."""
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
                status = response.status_code
                predictions = response.json() if status == 200 else None
            finally:
                response.close()
            if status != 200:
                self._report.report("HTTP %d" % status)
                return
            soonest = sorted(predictions, key=lambda p: p["timeToStation"])[:4]
            self.arrivals = [(_route_label(p), round(p["timeToStation"] / 60)) for p in soonest]
            self._report.report("ok")
        except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
            # Network/API hiccup on a home LAN device — keep showing the last
            # known arrivals (or the "no data" marquee) rather than crash the
            # render loop; retried next refresh interval.
            self._report.report_error(error)

    def render(self, now):
        # London-bus red, unlike the other apps' shared green.
        icon = centered_icon("bus", "#e1251b")
        if not self.arrivals:
            return self._no_data.render(icon=icon)
        # The soonest arrival is the big white answer on the first row; the ones after it are small
        # context below, in the same red as the icon: just their minutes, as the line is the same.
        route, minutes = self.arrivals[0]
        text = "%s %dM" % (route, minutes)
        rows = [Text(x=centered_x(text, "large", MATRIX_WIDTH), y=ROW1_Y, text=text, color="#ffffff", size="large")]
        later = ["%dM" % minutes for _route, minutes in self.arrivals[1:]]
        # Drop trailing arrivals until the row fits the strip, rather than let it run off the edge.
        while later and text_pixel_width("THEN " + ",".join(later), "small") > MATRIX_WIDTH:
            later.pop()
        if later:
            text = "THEN " + ",".join(later)
            rows.append(
                Text(x=centered_x(text, "small", MATRIX_WIDTH), y=ROW2_Y + 1, text=text, color="#e1251b", size="small")
            )
        return AppFrame(icon=icon, rows=rows)
