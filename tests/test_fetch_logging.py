from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

import pytest

from matrix_apps.apps.bus import BusApp
from matrix_apps.apps.football import FootballApp
from matrix_apps.apps.trains import TrainsApp
from matrix_apps.apps.tube_station import TubeStationApp
from matrix_apps.apps.tube_status import TubeStatusApp
from matrix_apps.apps.weather import WeatherApp

NOW = datetime(2024, 1, 1, 9, 0, 0, tzinfo=dt_timezone.utc)
STEP = timedelta(hours=2)  # longer than every app's refresh interval, so each update fetches
SECRET = "SECRET-API-KEY"

FIXTURE = {
    "response": [
        {
            "fixture": {"id": 7, "status": {"short": "NS"}, "date": "2024-01-06T15:00:00+00:00"},
            "teams": {"home": {"id": 1, "name": "AFC Wimbledon"}, "away": {"id": 2, "name": "Bristol Rovers"}},
            "goals": {"home": None, "away": None},
        }
    ]
}

# name, app factory, a response body the app parses, and the console name the app reports under
APPS = [
    ("bus", lambda: BusApp(SECRET, "490010xxx", "94"), [{"lineName": "94", "timeToStation": 180}], "bus_490010xxx_94"),
    (
        "weather",
        lambda: WeatherApp(SECRET, "London,UK"),
        {"main": {"temp": 18.6}, "weather": [{"main": "Rain"}]},
        "weather_London,UK",
    ),
    (
        "trains",
        lambda: TrainsApp(SECRET, "VIC", "BMS"),
        {"trainServices": [{"std": "14:32", "etd": "On time"}]},
        "trains_VIC_BMS",
    ),
    (
        "tube_status",
        lambda: TubeStatusApp(SECRET, "district"),
        [{"lineStatuses": [{"statusSeverity": 10, "statusSeverityDescription": "Good Service"}]}],
        "tube_status_district",
    ),
    (
        "tube_station",
        lambda: TubeStationApp(SECRET, "940GZZLUSFS", "district", "eastbound"),
        [{"lineId": "district", "platformName": "Eastbound - Platform 1", "timeToStation": 180}],
        "tube_station_940GZZLUSFS_district_eastbound",
    ),
    ("football", lambda: FootballApp(SECRET, "1", "AFCW", "AFC Wimbledon"), FIXTURE, "football_1"),
]
APP_IDS = [app[0] for app in APPS]


class FakeResponse:
    def __init__(self, data, status_code=200):
        self._data = data
        self.status_code = status_code

    def json(self):
        if self.status_code != 200:
            raise AssertionError("the body of a non-200 response must not be parsed")
        return self._data

    def close(self):
        pass


class FakeSession:
    def __init__(self, responses):
        self._responses = list(responses)

    # The football app passes headers; the others do not.
    def get(self, url, headers=None):
        response = self._responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response if isinstance(response, FakeResponse) else FakeResponse(response)


def _run(factory, responses):
    app = factory()
    session = FakeSession(responses)
    for index in range(len(responses)):
        app.update(NOW + index * STEP, session)
    return app


def _lines(capsys):
    return [line.split("] ", 1)[1] for line in capsys.readouterr().out.splitlines()]


@pytest.mark.parametrize("_, factory, body, name", APPS, ids=APP_IDS)
def test_a_successful_fetch_is_logged_once(capsys, _, factory, body, name):
    _run(factory, [body, body, body])
    assert _lines(capsys) == ["%s: ok" % name]


@pytest.mark.parametrize("_, factory, body, name", APPS, ids=APP_IDS)
def test_a_non_200_response_logs_the_status_and_is_not_parsed(capsys, _, factory, body, name):
    _run(factory, [FakeResponse(body, status_code=401)])
    assert _lines(capsys) == ["%s: HTTP 401" % name]


@pytest.mark.parametrize("_, factory, body, name", APPS, ids=APP_IDS)
def test_a_non_200_response_keeps_the_last_data(capsys, _, factory, body, name):
    app = _run(factory, [body])
    data = {key: value for key, value in vars(app).items() if not key.startswith("_")}
    app.update(NOW + 5 * STEP, FakeSession([FakeResponse(body, status_code=500)]))
    assert {key: value for key, value in vars(app).items() if not key.startswith("_")} == data


@pytest.mark.parametrize("_, factory, body, name", APPS, ids=APP_IDS)
def test_an_exception_logs_its_type_and_message(capsys, _, factory, body, name):
    _run(factory, [ConnectionError("network down")])
    assert _lines(capsys) == ["%s: ConnectionError: network down" % name]


@pytest.mark.parametrize("_, factory, body, name", APPS, ids=APP_IDS)
def test_a_failure_and_the_recovery_are_each_logged_once(capsys, _, factory, body, name):
    failure = FakeResponse(body, status_code=503)
    _run(factory, [body, failure, failure, body, body])
    assert _lines(capsys) == ["%s: ok" % name, "%s: HTTP 503" % name, "%s: ok" % name]


@pytest.mark.parametrize("_, factory, body, name", APPS, ids=APP_IDS)
def test_no_log_line_contains_the_api_key_or_a_url(capsys, _, factory, body, name):
    _run(factory, [body, FakeResponse(body, status_code=401), ConnectionError("network down"), body])
    out = capsys.readouterr().out
    assert out
    assert SECRET not in out
    assert "http" not in out.replace("HTTP", "")


def test_football_logs_an_api_error_in_a_200_response_by_its_field_names(capsys):
    _run(
        lambda: FootballApp(SECRET, "1", "AFCW", "AFC Wimbledon"),
        [{"errors": {"requests": "limit reached"}, "response": []}],
    )
    assert _lines(capsys) == ["football_1: API error: requests"]


def test_football_logs_an_api_error_list_without_its_text(capsys):
    _run(
        lambda: FootballApp(SECRET, "1", "AFCW", "AFC Wimbledon"),
        [{"errors": ["Your key %s is not valid" % SECRET], "response": []}],
    )
    assert _lines(capsys) == ["football_1: API error: unrecognised"]


@pytest.mark.parametrize("_, factory, body, name", APPS, ids=APP_IDS)
def test_an_exception_message_containing_the_url_is_redacted(capsys, _, factory, body, name):
    url = "https://api.example.com/path?appid=%s" % SECRET
    _run(factory, [OSError("Failed to fetch %s: timed out" % url)])
    assert _lines(capsys) == ["%s: OSError: Failed to fetch <url> timed out" % name]


def test_football_logs_ok_when_the_api_answers_with_no_fixture(capsys):
    _run(lambda: FootballApp(SECRET, "1", "AFCW", "AFC Wimbledon"), [{"errors": [], "response": []}])
    assert _lines(capsys) == ["football_1: ok"]
