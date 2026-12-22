from ..core.clock import timedelta
from ..core.draw_commands import AppFrame, Text, centered_x
from ..core.http import build_url
from ..core.layout import MATRIX_WIDTH, ROW1_Y, ROW2_Y
from ..core.log import FetchReport
from ..core.marquee import NoDataMarquee
from ..core.pixel_icons import centered_icon
from ..core.status import status_color
from .base import App

REFRESH_INTERVAL = timedelta(seconds=30)
# National Rail's Live Departure Board, through the Rail Data Marketplace gateway; the key goes in the x-apikey header.
BOARD_URL = "https://api1.raildata.org.uk/1010-live-departure-board-dep1_2/LDBWS/api/20220120/GetDepartureBoard/"
# The next few departures are enough to tell whether the route is running well.
BOARD_ROWS = 5
NO_DATA_TEXT = "NO TRAIN DATA"


def board_request(api_key, station, to_station=None, rows=BOARD_ROWS):
    """The URL and the headers to fetch the next `rows` departures from `station`.

    With `to_station`, only trains calling there are listed. The key goes in the x-apikey header, never in the URL;
    without a key the headers are empty and the service answers 401. A key given as a number is sent as text, since the
    library refuses any other type with an error that quotes the key, which would be logged.
    """
    params = {"filterCrs": to_station, "filterType": "to"} if to_station else {}
    params["numRows"] = rows
    return build_url(f"{BOARD_URL}{station}", params), ({"x-apikey": str(api_key)} if api_key else {})


def _bucket_from_services(services):
    """Derive a GOOD/MINOR/SEVERE bucket for the route from its next scheduled
    departures — no services scheduled is treated as "no data" (None) rather
    than a severity, since it usually just means end of service, not disruption.

    Any cancelled departure makes the bucket SEVERE. Otherwise an estimate other than "On time" makes it MINOR,
    and a missing estimate does not count as a delay."""
    if not services:
        return None
    etds = [service.get("etd") for service in services]
    if any(etd == "Cancelled" for etd in etds):
        return "SEVERE"
    if any(etd not in (None, "On time") for etd in etds):
        return "MINOR"
    return "GOOD"


class UkTrainStatusApp(App):
    """National Rail service status between two stations, bucketed to
    GOOD/MINOR/SEVERE from the next scheduled departures (from National Rail's
    Live Departure Board on the Rail Data Marketplace) — not verbatim disruption text."""

    dot_color = "#3cff5a"

    def __init__(self, api_key, from_station, to_station):
        """Create the status app for trains from `from_station` to `to_station`, both three-letter station codes.

        `api_key` is the Rail Data Marketplace key for the Live Departure Board.
        """
        self.name = f"uk_train_status_{from_station}_{to_station}"
        self.api_key = api_key
        self.from_station = from_station
        self.to_station = to_station
        self.status = None
        self._last_fetch = None
        self._report = FetchReport(self.name)
        self._no_data = NoDataMarquee(NO_DATA_TEXT)
        self.scroll_rows = (self._no_data.row,)

    def update(self, now, session):
        """Fetch the service status at most once per REFRESH_INTERVAL. Does nothing when `session` is None.

        A non-200 response or a failed request keeps the previous status, and the attempt still counts towards
        REFRESH_INTERVAL.
        """
        if session is None:
            return
        if self._last_fetch is not None and now - self._last_fetch < REFRESH_INTERVAL:
            return
        self._last_fetch = now
        try:
            url, headers = board_request(self.api_key, self.from_station, self.to_station)
            response = session.get(url, headers=headers)
            try:
                status = response.status_code
                data = response.json() if status == 200 else None
            finally:
                response.close()
            if status != 200:
                self._report.report("HTTP %d" % status)
                return
            self.status = _bucket_from_services(data.get("trainServices") or [])
            self._report.report("ok")
        except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
            # Network/API hiccup on a home LAN device — keep showing the last
            # known status (or the "no data" marquee) rather than crash the
            # render loop; retried next refresh interval.
            self._report.report_error(error)

    def render(self, now):
        """Build the frame: the route as FROM-TO in small text on the first row, and the bucket in large text on the
        second, coloured by its status. Shows the no-data marquee until a status is known."""
        icon = centered_icon("train", "#a0a0a0")
        if self.status is None:
            return self._no_data.render(icon=icon)
        route_text = "%s-%s" % (self.from_station, self.to_station)
        return AppFrame(
            icon=icon,
            rows=[
                Text(
                    x=centered_x(route_text, "small", MATRIX_WIDTH),
                    y=ROW1_Y,
                    text=route_text,
                    color="#a0a0a0",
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
