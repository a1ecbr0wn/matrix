from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

from matrix_apps.apps.weather import WeatherApp
from matrix_apps.core.draw_commands import AppFrame, Icon, Text

NOW = datetime(2024, 1, 1, 9, 0, 0, tzinfo=dt_timezone.utc)

# "NO WEATHER DATA" is 60px in the small font — it fits the 64px bottom
# strip, so the no-data placeholder renders statically centered (see core.marquee).
NO_DATA_FRAME = AppFrame(icon=None, rows=[Text(x=2, y=16, text="NO WEATHER DATA", color="#a0a0a0", size="small")])


class FakeResponse:
    status_code = 200

    def __init__(self, data):
        self._data = data
        self.closed = False

    def json(self):
        return self._data

    def close(self):
        self.closed = True


class FakeSession:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    # Same signature as adafruit_requests.Session.get: no params argument.
    def get(self, url):
        self.calls.append(url)
        response = self._responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return FakeResponse(response)


OWM_RESPONSE = {
    "main": {"temp": 18.6},
    "weather": [{"main": "Rain", "description": "light rain"}],
}


def test_render_before_first_update_shows_no_data_placeholder():
    app = WeatherApp("key", "London,UK")
    assert app.render(NOW) == NO_DATA_FRAME


def test_update_with_no_session_leaves_placeholder():
    app = WeatherApp("key", "London,UK")
    app.update(NOW, session=None)
    assert app.render(NOW) == NO_DATA_FRAME


def test_update_parses_temperature_and_condition():
    session = FakeSession([OWM_RESPONSE])
    app = WeatherApp("key", "London,UK")
    app.update(NOW, session)
    assert app.temp_c == 19
    assert app.condition == "Rain"
    assert session.calls == ["https://api.openweathermap.org/data/2.5/weather?q=London%2CUK&appid=key&units=metric"]


def test_render_returns_icon_and_temperature_after_update():
    session = FakeSession([OWM_RESPONSE])
    app = WeatherApp("key", "London,UK")
    app.update(NOW, session)
    assert app.render(NOW) == AppFrame(
        icon=Icon(x=8, y=2, name="cloud_rain", color="#b4dcff"),
        rows=[
            Text(x=24, y=16, text="RAIN", color="#a0a0a0", size="small"),
            Text(x=20, y=24, text="19 C", color="#3cff5a", size="large"),
        ],
    )


def test_unknown_condition_falls_back_to_cloud_icon():
    session = FakeSession([{"main": {"temp": 10.0}, "weather": [{"main": "Squall"}]}])
    app = WeatherApp("key", "London,UK")
    app.update(NOW, session)
    assert app.render(NOW).icon == Icon(x=8, y=2, name="cloud", color="#b4dcff")


def test_second_update_within_refresh_interval_does_not_refetch():
    session = FakeSession([OWM_RESPONSE])
    app = WeatherApp("key", "London,UK")
    app.update(NOW, session)
    app.update(NOW + timedelta(minutes=1), session)
    assert len(session.calls) == 1


def test_update_after_refresh_interval_refetches():
    session = FakeSession([OWM_RESPONSE, OWM_RESPONSE])
    app = WeatherApp("key", "London,UK")
    app.update(NOW, session)
    app.update(NOW + timedelta(minutes=11), session)
    assert len(session.calls) == 2


def test_request_failure_keeps_previous_reading():
    session = FakeSession([OWM_RESPONSE, ConnectionError("network down")])
    app = WeatherApp("key", "London,UK")
    app.update(NOW, session)
    app.update(NOW + timedelta(minutes=11), session)
    assert app.temp_c == 19
    assert app.condition == "Rain"


def test_first_request_failure_keeps_placeholder():
    session = FakeSession([ConnectionError("network down")])
    app = WeatherApp("key", "London,UK")
    app.update(NOW, session)
    assert app.render(NOW) == NO_DATA_FRAME
