from ..core.draw_commands import AppFrame, Text, centered_x, text_pixel_width
from ..core.http import build_url
from ..core.layout import MATRIX_WIDTH, ROW1_Y, ROW2_Y
from ..core.log import FetchReport
from ..core.marquee import NoDataMarquee
from ..core.pixel_icons import centered_icon
from .base import App
from .tube_status import DEFAULT_LINE_COLOR, LINE_COLORS, NO_DATA_TEXT, REFRESH_INTERVAL, ROUNDEL_RED

# Longest label shown on the first row: the small font is 4 px a character, so 16 fill the 64 px strip. A
# configured label beyond this is cut off.
MAX_LABEL_LENGTH = 16
# The soonest train and up to three later ones are kept. At most three fit the 64 px strip (the soonest and
# up to two later), so render() drops the rest.
KEPT_TRAINS = 4


class TubeStationApp(App):
    """TfL arrivals at one Underground station: the soonest trains of one line on the platforms
    heading one way, e.g. the District line eastbound at Southfields."""

    dot_color = "#3cff5a"

    def __init__(self, api_key, station_id, line_id, direction, label=None):
        """Create the app for one line's trains heading one way at one station.

        Raises ValueError if direction is empty. The label defaults to the first three letters of line_id,
        upper-cased, and is cut to MAX_LABEL_LENGTH characters whether it was given or defaulted.
        """
        if not direction:
            raise ValueError("tube_station needs a direction such as 'eastbound'")
        self.name = "tube_station_%s_%s_%s" % (station_id, line_id, direction)
        self.api_key = api_key
        self.station_id = station_id
        self.line_id = line_id
        self.direction = direction
        self.label = (label or line_id[:3].upper())[:MAX_LABEL_LENGTH]
        self.arrivals = []
        self._last_fetch = None
        self._report = FetchReport(self.name)
        self._no_data = NoDataMarquee(NO_DATA_TEXT)
        self.scroll_rows = (self._no_data.row,)

    def update(self, now, session):
        """Fetch the station's arrivals at most once per REFRESH_INTERVAL.

        Stores the whole minutes until the soonest KEPT_TRAINS trains of the configured line whose platform name
        starts with the configured direction, ignoring case. A non-200 response or a failed request keeps the
        previous trains, and the attempt still counts towards REFRESH_INTERVAL.
        """
        if session is None:
            return
        if self._last_fetch is not None and now - self._last_fetch < REFRESH_INTERVAL:
            return
        self._last_fetch = now
        try:
            response = session.get(
                build_url("https://api.tfl.gov.uk/StopPoint/%s/Arrivals" % self.station_id, {"app_key": self.api_key})
            )
            try:
                status = response.status_code
                predictions = response.json() if status == 200 else None
            finally:
                response.close()
            if status != 200:
                self._report.report("HTTP %d" % status)
                return
            direction = self.direction.lower()
            matching = [
                p
                for p in predictions
                if p["lineId"] == self.line_id and (p.get("platformName") or "").lower().startswith(direction)
            ]
            soonest = sorted(matching, key=lambda p: p["timeToStation"])[:KEPT_TRAINS]
            self.arrivals = [round(p["timeToStation"] / 60) for p in soonest]
            self._report.report("ok")
        except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
            # Network/API hiccup on a home LAN device — keep showing the last known trains (or the
            # "no data" marquee) rather than crash the render loop; retried next refresh interval.
            self._report.report_error(error)

    def render(self, now):
        """Build the frame: the label small on the first row, and the minutes of the soonest train and the
        later ones large on the second, both in the line's colour as in the line status app.

        Shows the no-data marquee when there are no arrivals. At most three trains fit the panel width (the
        soonest and up to two later ones): trailing trains are dropped until the second row fits, and the soonest
        is always kept.
        """
        icon = centered_icon("tfl_roundel", ROUNDEL_RED)
        if not self.arrivals:
            return self._no_data.render(icon=icon)
        color = LINE_COLORS.get(self.line_id, DEFAULT_LINE_COLOR)
        minutes = ["%dM" % arrival for arrival in self.arrivals]
        # Drop trailing trains until the row fits the strip, rather than let it run off the edge.
        while len(minutes) > 1 and text_pixel_width(" ".join(minutes), "large") > MATRIX_WIDTH:
            minutes.pop()
        times = " ".join(minutes)
        return AppFrame(
            icon=icon,
            rows=[
                Text(
                    x=centered_x(self.label, "small", MATRIX_WIDTH),
                    y=ROW1_Y,
                    text=self.label,
                    color=color,
                    size="small",
                ),
                Text(x=centered_x(times, "large", MATRIX_WIDTH), y=ROW2_Y, text=times, color=color, size="large"),
            ],
        )
