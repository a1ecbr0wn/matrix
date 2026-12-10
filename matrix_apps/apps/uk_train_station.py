from ..core.clock import timedelta, to_local
from ..core.draw_commands import AppFrame, Text, centered_x
from ..core.layout import MATRIX_WIDTH, ROW1_Y, ROW2_Y
from ..core.log import FetchReport
from ..core.marquee import NoDataMarquee, ScrollingRow
from ..core.pixel_icons import centered_icon
from .base import App
from .uk_train_status import NO_DATA_TEXT, REFRESH_INTERVAL, board_request

# The soonest train and up to two later ones are shown; the second row of later times then always fits the strip.
KEPT_TRAINS = 3
ON_TIME_COLOR = "#ffffff"
LATE_COLOR = "#ffb000"
CANCELLED_COLOR = "#ff3030"
LATER_COLOR = "#a0a0a0"
# The last board is shown for this long when fetches fail; after that the trains it lists would have left.
STALE_AFTER = timedelta(minutes=5)
# The board gives times of day on the station's clock, whatever the timezone of the display.
STATION_TZ = "Europe/London"
MINUTES_A_DAY = 24 * 60


def _minute_of_day(text):
    """The minutes since midnight of a board time such as "17:40". Raises ValueError for any other text."""
    if not isinstance(text, str) or len(text) != 5 or text[2] != ":" or not (text[:2] + text[3:]).isdigit():
        raise ValueError(f"not a time of day: {text!r}")
    hours, minutes = int(text[:2]), int(text[3:])
    if hours > 23 or minutes > 59:
        raise ValueError(f"not a time of day: {text!r}")
    return hours * 60 + minutes


# The last (clock reading and UTC offset of `now`, minute of day at the station), as the conversion is slow.
_station_minute = (None, 0)


def _station_minute_of_day(now):
    """The minute of day on the station's clock at `now`, from a conversion made at most once a minute."""
    global _station_minute
    key = (now.year, now.month, now.day, now.hour, now.minute, now.utcoffset())
    if _station_minute[0] != key:
        local = to_local(now, STATION_TZ)
        _station_minute = (key, local.hour * 60 + local.minute)
    return _station_minute[1]


def minutes_until(minute_of_day, now):
    """Whole minutes from `now` (an aware datetime) to the next time that is `minute_of_day` on the station's clock.

    The seconds are ignored, as on a departure board. A train that left up to twelve hours ago counts as 0, and a
    time just after midnight counts from the evening before, so the count is right either side of midnight. The count
    is the difference of the two clock readings, so it is out by an hour for a train within an hour of the clocks
    changing.
    """
    gap = (minute_of_day - _station_minute_of_day(now) + MINUTES_A_DAY // 2) % MINUTES_A_DAY - MINUTES_A_DAY // 2
    return max(gap, 0)


def _train(service):
    """One departure from the board as (minute of day, state, destination).

    The minute of day is that of the expected time when the board gives a time, and of the scheduled one otherwise.
    The state is "on time", "late" (an expected time that differs from the scheduled one, "Delayed" with no
    estimate, or an estimate that is not a time) or "cancelled". The destination is the first one listed, in
    capitals, or empty. The cancelled flag and the destinations may be missing from a service, which then counts as
    not cancelled and with no destination. Raises ValueError when the scheduled time is not a time of day.
    """
    scheduled = service["std"]
    expected = service["etd"]
    due = _minute_of_day(scheduled)
    places = service.get("destination") or []
    destination = places[0]["locationName"].upper() if places else ""
    if service.get("isCancelled") or expected == "Cancelled":
        return due, "cancelled", destination
    if expected == "On time":
        return due, "on time", destination
    if expected == "Delayed":
        return due, "late", destination
    try:
        estimate = _minute_of_day(expected)
    except ValueError:
        return due, "late", destination
    return estimate, ("on time" if expected == scheduled else "late"), destination


class UkTrainStationApp(App):
    """National Rail departures from one station: the minutes to the soonest train with its destination, and to the
    next two, optionally only trains calling at one other station."""

    dot_color = "#3cff5a"

    def __init__(self, api_key, station, to_station=None):
        """Create the app for the departures from `station`, a three-letter station code such as WIM.

        `api_key` is the Rail Data Marketplace key for the Live Departure Board. With `to_station`, a code such as
        WAT, only trains calling there are shown. The app is named after both.
        """
        self.name = f"uk_train_station_{station}" if to_station is None else f"uk_train_station_{station}_{to_station}"
        self.api_key = api_key
        self.station = station
        self.to_station = to_station
        self.trains = []
        self._last_fetch = None
        self._board_time = None
        self._report = FetchReport(self.name)
        self._first_row = ScrollingRow(ROW1_Y, size="large")
        self._no_data = NoDataMarquee(NO_DATA_TEXT)
        self.scroll_rows = (self._first_row, self._no_data.row)

    def update(self, now, session):
        """Fetch the departure board at most once per REFRESH_INTERVAL. Does nothing when `session` is None.

        Keeps the soonest KEPT_TRAINS trains in the order the board gives them, leaving out a service that cannot be
        read (a scheduled time that is not a time of day, or a missing field). When none can be read, or on a non-200
        response or a failed request, the previous trains are kept, and render() shows them for STALE_AFTER after the
        last good board. The attempt still counts towards REFRESH_INTERVAL.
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
            services = data.get("trainServices") or []
            trains = []
            for service in services:
                try:
                    trains.append(_train(service))
                except (ValueError, KeyError, IndexError, TypeError):  # one odd service does not hide the others
                    continue
                if len(trains) == KEPT_TRAINS:
                    break
            if services and not trains:
                self._report.report("no service could be read")  # a board nothing could be read from is not "no trains"
                return
            self.trains = trains
            self._board_time = now
            self._report.report("ok")
        except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
            # Network/API hiccup on a home LAN device — keep showing the last known trains (or the "no data"
            # marquee) rather than crash the render loop; retried next refresh interval.
            self._report.report_error(error)

    def render(self, now):
        """Build the frame: the minutes to the soonest train and its destination large on the first row, coloured by
        its state, and the minutes to the later trains small on the second. The minutes are counted from `now`, so
        they fall between fetches.

        A cancelled train is marked CANC after its minutes. The second row is only drawn when there is more than one
        train. Shows the no-data marquee when there are no trains or the last good board is older than STALE_AFTER.
        The first row scrolls when it is wider than the panel.
        """
        icon = centered_icon("train", "#a0a0a0")
        if self._board_time is None or not self.trains or now - self._board_time > STALE_AFTER:
            # A scroll left half done cannot finish once the row is no longer drawn, so it must not hold the slot.
            self._first_row.reset()
            return self._no_data.render(icon=icon)
        due, state, destination = self.trains[0]
        words = [f"{minutes_until(due, now)}M"]
        if state == "cancelled":
            words.append("CANC")
        if destination:
            words.append(destination)
        self._first_row.color = {"on time": ON_TIME_COLOR, "late": LATE_COLOR, "cancelled": CANCELLED_COLOR}[state]
        rows = [self._first_row.render(" ".join(words))]
        if len(self.trains) > 1:
            later = "THEN " + ",".join(f"{minutes_until(train[0], now)}M" for train in self.trains[1:])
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
