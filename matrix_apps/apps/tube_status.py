from ..core.clock import timedelta
from ..core.draw_commands import AppFrame, Text, centered_x
from ..core.http import build_url
from ..core.layout import MATRIX_WIDTH, ROW1_Y, ROW2_Y
from ..core.log import FetchReport
from ..core.marquee import NoDataMarquee
from ..core.pixel_icons import centered_icon
from ..core.status import status_color
from .base import App

# The roundel's real colours come from ICON_PALETTES (core.pixel_icons);
# this tint only covers layers the palette doesn't map (currently none).
ROUNDEL_RED = "#dc241f"

REFRESH_INTERVAL = timedelta(seconds=30)
NO_DATA_TEXT = "NO TUBE DATA"

# Official TfL line colours, keyed by the API's line id. Northern's official
# colour is black — invisible on the panel — so white stands in for it.
LINE_COLORS = {
    "bakerloo": "#b36305",
    "central": "#e32017",
    "circle": "#ffd300",
    "district": "#00782a",
    "hammersmith-city": "#f3a9bb",
    "jubilee": "#a0a5a9",
    "metropolitan": "#9b0056",
    "northern": "#ffffff",
    "piccadilly": "#003688",
    "victoria": "#0098d4",
    "waterloo-city": "#95cdba",
    "elizabeth": "#6950a1",
}
DEFAULT_LINE_COLOR = "#a0a0a0"


def _bucket(description):
    if description == "Good Service":
        return "GOOD"
    if "Minor" in description:
        return "MINOR"
    return "SEVERE"


class TubeStatusApp(App):
    """London Underground (Tube) line status from TfL for a configured line, bucketed to
    GOOD/MINOR/SEVERE — the worst of the line's current statuses if more than one applies."""

    dot_color = "#3cff5a"

    def __init__(self, api_key, line_id):
        self.name = "tube_status_%s" % line_id
        self.api_key = api_key
        self.line_id = line_id
        self.status = None
        self._last_fetch = None
        self._report = FetchReport(self.name)
        self._no_data = NoDataMarquee(NO_DATA_TEXT)
        self.scroll_rows = (self._no_data.row,)

    def update(self, now, session):
        """Fetch the line status at most once per REFRESH_INTERVAL. A non-200 response keeps the previous status."""
        if session is None:
            return
        if self._last_fetch is not None and now - self._last_fetch < REFRESH_INTERVAL:
            return
        self._last_fetch = now
        try:
            response = session.get(
                build_url("https://api.tfl.gov.uk/Line/%s/Status" % self.line_id, {"app_key": self.api_key})
            )
            try:
                status = response.status_code
                data = response.json() if status == 200 else None
            finally:
                response.close()
            if status != 200:
                self._report.report("HTTP %d" % status)
                return
            worst = min(data[0]["lineStatuses"], key=lambda s: s["statusSeverity"])
            self.status = _bucket(worst["statusSeverityDescription"])
            self._report.report("ok")
        except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
            # Network/API hiccup on a home LAN device — keep showing the last
            # known status (or the "no data" marquee) rather than crash the
            # render loop; retried next refresh interval.
            self._report.report_error(error)

    def render(self, now):
        icon = centered_icon("tfl_roundel", ROUNDEL_RED)
        if self.status is None:
            return self._no_data.render(icon=icon)
        # The line also identifies itself by its official colour on the name row.
        line_color = LINE_COLORS.get(self.line_id, DEFAULT_LINE_COLOR)
        return AppFrame(
            icon=icon,
            rows=[
                # The full-width bottom strip fits 16 small chars (64px at
                # 4px/char), enough for every real line id (the longest,
                # "hammersmith-city", is 16) — no clamp needed.
                Text(
                    x=centered_x(self.line_id, "small", MATRIX_WIDTH),
                    y=ROW1_Y,
                    text=self.line_id,
                    color=line_color,
                    size="small",
                ),
                Text(
                    x=centered_x(self.status, "large", MATRIX_WIDTH),
                    y=ROW2_Y,
                    text=self.status,
                    color=status_color(self.status),
                    size="large",
                ),
            ],
        )
