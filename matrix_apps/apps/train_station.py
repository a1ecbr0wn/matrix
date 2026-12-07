from ..core.draw_commands import AppFrame, Text, centered_x
from ..core.layout import MATRIX_WIDTH, ROW1_Y, ROW2_Y
from ..core.log import FetchReport
from ..core.marquee import NoDataMarquee, ScrollingRow
from ..core.pixel_icons import centered_icon
from .base import App
from .train_status import NO_DATA_TEXT, REFRESH_INTERVAL, board_request

# The soonest train and up to two later ones are shown; the second row of later times then always fits the strip.
KEPT_TRAINS = 3
ON_TIME_COLOR = "#ffffff"
LATE_COLOR = "#ffb000"
CANCELLED_COLOR = "#ff3030"
LATER_COLOR = "#a0a0a0"


def _train(service):
    """One departure from the board as (time, state, destination).

    The time is the expected one when the board gives a time, and the scheduled one otherwise. The state is
    "on time", "late" (an expected time that differs from the scheduled one, or "Delayed" with no estimate) or
    "cancelled". The destination is the first one listed, in capitals, or empty. The cancelled flag and the
    destinations may be missing from a service, which then counts as not cancelled and with no destination.
    """
    scheduled = service["std"]
    expected = service["etd"]
    places = service.get("destination") or []
    destination = places[0]["locationName"].upper() if places else ""
    if service.get("isCancelled") or expected == "Cancelled":
        return scheduled, "cancelled", destination
    if expected == "On time":
        return scheduled, "on time", destination
    if expected == "Delayed":
        return scheduled, "late", destination
    return expected, ("on time" if expected == scheduled else "late"), destination


class TrainStationApp(App):
    """National Rail departures from one station: the soonest train with its destination, and the times of the
    next two, optionally only trains calling at one other station."""

    dot_color = "#3cff5a"

    def __init__(self, api_key, station, to_station=None):
        """Create the app for the departures from `station`, a three-letter station code such as WIM.

        `api_key` is the Rail Data Marketplace key for the Live Departure Board. With `to_station`, a code such as
        WAT, only trains calling there are shown. The app is named after both.
        """
        self.name = f"train_station_{station}" if to_station is None else f"train_station_{station}_{to_station}"
        self.api_key = api_key
        self.station = station
        self.to_station = to_station
        self.trains = []
        self._last_fetch = None
        self._report = FetchReport(self.name)
        self._first_row = ScrollingRow(ROW1_Y, size="large")
        self._no_data = NoDataMarquee(NO_DATA_TEXT)
        self.scroll_rows = (self._first_row, self._no_data.row)

    def update(self, now, session):
        """Fetch the departure board at most once per REFRESH_INTERVAL. Does nothing when `session` is None.

        Keeps the soonest KEPT_TRAINS trains in the order the board gives them. A non-200 response or a failed
        request keeps the previous trains, and the attempt still counts towards REFRESH_INTERVAL.
        """
        if session is None:
            return
        if self._last_fetch is not None and now - self._last_fetch < REFRESH_INTERVAL:
            return
        self._last_fetch = now
        try:
            url, headers = board_request(self.api_key, self.station, self.to_station, KEPT_TRAINS)
            response = session.get(url, headers=headers)
            try:
                status = response.status_code
                data = response.json() if status == 200 else None
            finally:
                response.close()
            if status != 200:
                self._report.report(f"HTTP {status}")
                return
            self.trains = [_train(service) for service in (data.get("trainServices") or [])[:KEPT_TRAINS]]
            self._report.report("ok")
        except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
            # Network/API hiccup on a home LAN device — keep showing the last known trains (or the "no data"
            # marquee) rather than crash the render loop; retried next refresh interval.
            self._report.report_error(error)

    def render(self, now):
        """Build the frame: the soonest train's time and destination large on the first row, coloured by its state,
        and the times of the later trains small on the second.

        A cancelled train is marked CANC after its time. The second row is only drawn when there is more than one
        train. Shows the no-data marquee when there are no trains. The first row scrolls when it is wider than the
        panel.
        """
        icon = centered_icon("train", "#a0a0a0")
        if not self.trains:
            # A scroll left half done cannot finish once the row is no longer drawn, so it must not hold the slot.
            self._first_row.reset()
            return self._no_data.render(icon=icon)
        time, state, destination = self.trains[0]
        words = [time, "CANC"] if state == "cancelled" else [time]
        if destination:
            words.append(destination)
        self._first_row.color = {"on time": ON_TIME_COLOR, "late": LATE_COLOR, "cancelled": CANCELLED_COLOR}[state]
        rows = [self._first_row.render(" ".join(words))]
        if len(self.trains) > 1:
            later = "THEN " + ",".join(train[0] for train in self.trains[1:])
            rows.append(
                Text(
                    x=centered_x(later, "small", MATRIX_WIDTH),
                    y=ROW2_Y + 1,
                    text=later,
                    color=LATER_COLOR,
                    size="small",
                )
            )
        return AppFrame(icon=icon, rows=rows)
