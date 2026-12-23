"""Canned network responses for the simulator's `test_mode` config key.

Lets apps whose update() takes a session (see apps.base.App) render realistic
looking data without ever touching the network — the simulator stays fully
offline either way (see __main__.py's module docstring); test_mode just swaps
the `None` session apps get by default for one that returns fixture data, so
the exact same update()/render() code path used on real hardware runs here too.
"""

from ..apps.claude_usage import ClaudeUsageApp
from ..core.clock import now_utc, to_local
from ..core.clock import timedelta as _timedelta


class _FakePage:
    """A response whose body is a page of bytes, read with iter_content as adafruit_requests does."""

    status_code = 200

    def __init__(self, body):
        self._body = body

    def iter_content(self, chunk_size=1):
        for start in range(0, len(self._body), chunk_size):
            yield self._body[start : start + chunk_size]

    def close(self):
        pass


class _FakeResponse:
    status_code = 200

    def __init__(self, data):
        self._data = data

    def json(self):
        return self._data

    def close(self):
        pass


WEATHER_CONDITIONS = [
    {"main": {"temp": 18.4}, "weather": [{"main": "Clouds", "description": "scattered clouds"}]},
    {"main": {"temp": 22.5}, "weather": [{"main": "Clear", "description": "clear sky"}]},
    {"main": {"temp": 14.1}, "weather": [{"main": "Rain", "description": "light rain"}]},
    {"main": {"temp": -1.0}, "weather": [{"main": "Snow", "description": "light snow"}]},
    {"main": {"temp": 19.8}, "weather": [{"main": "Thunderstorm", "description": "thunderstorm"}]},
    {"main": {"temp": 9.2}, "weather": [{"main": "Mist", "description": "mist"}]},
]

BUS_ARRIVALS = [
    {"lineName": "94", "timeToStation": 180, "destinationName": "Acton"},
    {"lineName": "148", "timeToStation": 420, "destinationName": "White City"},
    {"lineName": "94", "timeToStation": 900, "destinationName": "Acton"},
]

# Station arrivals for the District line, as StopPoint/<station>/Arrivals returns them: both platforms,
# so the app has to pick its direction.
STATION_ARRIVALS = [
    {"lineId": "district", "platformName": "Eastbound - Platform 1", "timeToStation": 166},
    {"lineId": "district", "platformName": "Westbound - Platform 2", "timeToStation": 18},
    {"lineId": "district", "platformName": "Eastbound - Platform 1", "timeToStation": 540},
    {"lineId": "district", "platformName": "Eastbound - Platform 1", "timeToStation": 1276},
    {"lineId": "district", "platformName": "Westbound - Platform 2", "timeToStation": 316},
]

TUBE_STATUSES = [
    [{"name": "District", "lineStatuses": [{"statusSeverity": 10, "statusSeverityDescription": "Good Service"}]}],
    [{"name": "District", "lineStatuses": [{"statusSeverity": 9, "statusSeverityDescription": "Minor Delays"}]}],
    [{"name": "District", "lineStatuses": [{"statusSeverity": 6, "statusSeverityDescription": "Severe Delays"}]}],
]

TRAIN_BOARDS = [
    {"trainServices": [{"std": "14:32", "etd": "On time"}]},
    {"trainServices": [{"std": "14:32", "etd": "14:40"}]},
    {"trainServices": [{"std": "14:32", "etd": "Cancelled"}]},
]


def _departure(std, etd, destination="London Waterloo", cancelled=False):
    """One departure of National Rail's Live Departure Board, with the fields the apps read."""
    return {
        "std": std,
        "etd": etd,
        "isCancelled": cancelled,
        "destination": [{"locationName": destination, "crs": "WAT"}],
    }


# The simulator's start, which the football fixtures and the train station boards are anchored to.
_TODAY = now_utc()


def _station_time(minutes):
    """The time of day on the station's clock, as the board writes it, `minutes` after the simulator started."""
    local = to_local(_TODAY + _timedelta(minutes=minutes), "Europe/London")
    return f"{local.hour:02d}:{local.minute:02d}"


# What the train station app asks for (three services), one board a fetch: on time, then late, then cancelled. The times
# are 5, 14 and 20 minutes after the simulator started, so the countdown has something to count.
STATION_BOARDS = [
    {
        "trainServices": [
            _departure(_station_time(5), "On time"),
            _departure(_station_time(14), "On time"),
            _departure(_station_time(20), "On time"),
        ]
    },
    {
        "trainServices": [
            _departure(_station_time(5), _station_time(11), "Richmond"),
            _departure(_station_time(14), "On time"),
            _departure(_station_time(20), "On time"),
        ]
    },
    {
        "trainServices": [
            _departure(_station_time(5), "Cancelled", cancelled=True),
            _departure(_station_time(14), "On time"),
            _departure(_station_time(20), "On time"),
        ]
    },
]


def _football_fixture(status, home_goals, away_goals, kickoff):
    """A TheSportsDB event list with one event: timestamps in UTC with no offset, scores as strings."""
    return {
        "events": [
            {
                "idEvent": "100",
                "strTimestamp": kickoff[:19],
                "strHomeTeam": "AFC Wimbledon",
                "strAwayTeam": "Bristol Rovers",
                "strStatus": status,
                "intHomeScore": None if home_goals is None else str(home_goals),
                "intAwayScore": None if away_goals is None else str(away_goals),
            }
        ]
    }


# Kickoffs are anchored to today so the simulator keeps showing a plausible
# upcoming fixture and a still-fresh result — FootballApp blanks results older
# than its RESULT_LINGER window, which a hardcoded past date would soon trip.
_UPCOMING_KICKOFF = (_TODAY + _timedelta(days=3)).replace(hour=15, minute=0, second=0).isoformat()
_RECENT_KICKOFF = (_TODAY - _timedelta(hours=3)).replace(minute=0, second=0).isoformat()

FOOTBALL_FIXTURES = [
    _football_fixture("NS", None, None, _UPCOMING_KICKOFF),
    _football_fixture("1H", 1, 0, _RECENT_KICKOFF),
    _football_fixture("FT", 2, 1, _RECENT_KICKOFF),
]


def _contributions_page():
    """A year of GitHub contribution cells in the markup the app parses: 53 weeks ending on a Monday,
    in weekday order like the real page, with a spread of levels."""
    cells = []
    for row in range(7):
        for col in range(53):
            if col == 52 and row > 1:
                continue
            level = (0, 0, 1, 0, 2, 0, 3, 1, 0, 4, 2)[(row * 5 + col * 3 + col // 7) % 11]
            cells.append(
                '<td tabindex="0" data-ix="%d" style="width: 10px" data-date="2025-01-01" '
                'id="contribution-day-component-%d-%d" data-level="%d" role="gridcell" '
                'class="ContributionCalendar-day"></td>' % (col, row, col, level)
            )
    return ("<table><tbody>" + "".join(cells) + "</tbody></table>").encode("utf-8")


CONTRIBUTIONS_PAGE = _contributions_page()


def _stock_chart(previous_close, wave, currency="USD", decimals=2):
    """A Yahoo chart answer for a market that opened 3 hours ago and closes in 3, with a close every 15 minutes since.

    `wave` is the day's shape: the close at each step is previous_close * (1 + wave(step)), so a demo symbol can rise,
    fall or hold, and the answer ends at a price that is also its regularMarketPrice.
    """
    now = int(_TODAY.timestamp())
    start, end = now - 3 * 3600, now + 3 * 3600
    times = list(range(start, now + 1, 900))
    closes = [round(previous_close * (1 + wave(step)), decimals) for step in range(len(times))]
    period = {"timezone": "UTC", "start": start, "end": end, "gmtoffset": 0}
    return {
        "chart": {
            "result": [
                {
                    "meta": {
                        "currency": currency,
                        "regularMarketPrice": closes[-1],
                        "chartPreviousClose": previous_close,
                        "priceHint": decimals,
                        "currentTradingPeriod": {"regular": period},
                        "tradingPeriods": [[period]],
                    },
                    "timestamp": times,
                    "indicators": {"quote": [{"close": closes}]},
                }
            ],
            "error": None,
        }
    }


# A demo day for each symbol the example configuration uses: a morning dip that recovers, a steady climb, a fall, and so
# on, so the list shows both colours and the chart shows a line that is not straight.
STOCK_CHARTS = {
    "/chart/TSLA?": [_stock_chart(393.33, lambda i: -0.012 + 0.0016 * i + 0.004 * ((i % 3) - 1))],
    "/chart/%5EGSPC?": [_stock_chart(7301.33, lambda i: 0.0008 * i - 0.0012 * (i % 4))],
    "/chart/%5EIXIC?": [_stock_chart(21480.5, lambda i: -0.0009 * i + 0.0007 * (i % 3))],
    "/chart/%5EFTSE?": [_stock_chart(9870.4, lambda i: 0.0005 * i - 0.0008 * (i % 3), currency="GBP")],
    "/chart/%5EDJI?": [_stock_chart(48250.2, lambda i: 0.0003 * i)],
    "/chart/VOD.L?": [_stock_chart(125.6, lambda i: 0.002 * i - 0.003 * (i % 2), currency="GBp")],
    "/chart/GBPUSD%3DX?": [_stock_chart(1.2774, lambda i: -0.0004 * i, decimals=4)],
}

# The claude_usage app is sent its numbers, not fetching them: (5-hour, 7-day) percentages, one pair a minute, for low
# usage, high usage and a limit with no value.
CLAUDE_USAGE = [(23, 41), (78, 100), (95, None)]


def send_claude_usage(apps, now):
    """Give every claude_usage app in `apps` the demo numbers for the minute of `now`, as the control API would."""
    five_hour, seven_day = CLAUDE_USAGE[now.minute % len(CLAUDE_USAGE)]
    for app in apps:
        if isinstance(app, ClaudeUsageApp):
            app.set_usage(five_hour, seven_day, now)


# Keyed by a substring of the request URL. Each fixture is a list, cycled
# through one step per matching get() call (one step per app fetch — see each
# app's REFRESH_INTERVAL) so the simulator demonstrates variety over time
# instead of freezing on one reading. BUS_ARRIVALS has just one entry since
# BusApp already varies its own display (two soonest arrivals from the same
# list). Bus and the tube apps all hit api.tfl.gov.uk, so they're keyed on their
# distinct path segments rather than the shared host.
FIXTURES = {
    "openweathermap.org": WEATHER_CONDITIONS,
    "/Arrivals/": [BUS_ARRIVALS],
    "/Status": TUBE_STATUSES,
    "/StopPoint/": [STATION_ARRIVALS],
    "numRows=5": TRAIN_BOARDS,
    "numRows=3": STATION_BOARDS,
    "thesportsdb.com": FOOTBALL_FIXTURES,
    "github.com": [CONTRIBUTIONS_PAGE],
    **STOCK_CHARTS,
}


class FakeTestSession:
    """A session-like object whose get() returns realistic canned data instead
    of making a real network request — cycling through each URL's fixture
    list one step per call."""

    def __init__(self):
        self._call_counts = {}

    # Same signature as adafruit_requests.Session.get: no params argument.
    def get(self, url, headers=None):
        for key, cycle in FIXTURES.items():
            if key in url:
                index = self._call_counts.get(key, 0)
                self._call_counts[key] = index + 1
                fixture = cycle[index % len(cycle)]
                return _FakePage(fixture) if isinstance(fixture, bytes) else _FakeResponse(fixture)
        raise LookupError("No test_mode fixture registered for URL: %s" % url)
