from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

from matrix_apps.apps.uk_train_status import UkTrainStatusApp, board_request
from matrix_apps.core.draw_commands import AppFrame, Icon, Text

BOARD_URL = "https://api1.raildata.org.uk/1010-live-departure-board-dep1_2/LDBWS/api/20220120/GetDepartureBoard/%s"
NOW = datetime(2024, 1, 1, 9, 0, 0, tzinfo=dt_timezone.utc)
TRAIN_ICON = Icon(x=8, y=5, name="train", color="#a0a0a0")
# "NO TRAIN DATA" is 52px in the small font — fits the 64px strip, renders
# statically centered; the train icon stays visible while data is missing.
NO_DATA_FRAME = AppFrame(icon=TRAIN_ICON, rows=[Text(x=6, y=16, text="NO TRAIN DATA", color="#a0a0a0", size="small")])


class FakeResponse:
    status_code = 200

    def __init__(self, data):
        self._data = data

    def json(self):
        return self._data

    def close(self):
        pass


class FakeSession:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []
        self.headers = []

    # Same signature as adafruit_requests.Session.get: no params argument.
    def get(self, url, headers=None):
        self.calls.append(url)
        self.headers.append(headers)
        response = self._responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return FakeResponse(response)


def _board(*etds):
    return {"trainServices": [{"std": "14:32", "etd": etd} for etd in etds]}


def test_render_before_first_update_shows_no_data_placeholder():
    app = UkTrainStatusApp("key", "VIC", "BMS")
    assert app.render(NOW) == NO_DATA_FRAME


def test_update_with_no_session_leaves_placeholder():
    app = UkTrainStatusApp("key", "VIC", "BMS")
    app.update(NOW, session=None)
    assert app.render(NOW) == NO_DATA_FRAME


def test_all_on_time_is_good():
    session = FakeSession([_board("On time", "On time")])
    app = UkTrainStatusApp("key", "VIC", "BMS")
    app.update(NOW, session)
    assert app.status == "GOOD"
    assert session.calls == [BOARD_URL % "VIC" + "?filterCrs=BMS&filterType=to&numRows=5"]


def test_the_api_key_is_sent_in_the_x_apikey_header_not_the_url():
    session = FakeSession([_board("On time")])
    app = UkTrainStatusApp("secret-key", "VIC", "BMS")
    app.update(NOW, session)
    assert session.headers == [{"x-apikey": "secret-key"}]
    assert "secret-key" not in session.calls[0]


def test_a_key_given_as_a_number_is_sent_as_text():
    # adafruit_requests refuses a header that is not text, and quotes its value in the error, which would be logged.
    _url, headers = board_request(12345, "VIC")
    assert headers == {"x-apikey": "12345"}


def test_update_without_api_key_sends_no_header():
    session = FakeSession([_board("On time")])
    app = UkTrainStatusApp(None, "VIC", "BMS")
    app.update(NOW, session)
    assert session.headers == [{}]


def test_delayed_service_is_minor():
    session = FakeSession([_board("On time", "14:40")])
    app = UkTrainStatusApp("key", "VIC", "BMS")
    app.update(NOW, session)
    assert app.status == "MINOR"


def test_cancelled_service_is_severe():
    session = FakeSession([_board("On time", "Cancelled")])
    app = UkTrainStatusApp("key", "VIC", "BMS")
    app.update(NOW, session)
    assert app.status == "SEVERE"


def test_no_scheduled_services_shows_placeholder():
    session = FakeSession([{"trainServices": []}])
    app = UkTrainStatusApp("key", "VIC", "BMS")
    app.update(NOW, session)
    assert app.status is None
    assert app.render(NOW) == NO_DATA_FRAME


def test_missing_train_services_key_shows_placeholder():
    session = FakeSession([{}])
    app = UkTrainStatusApp("key", "VIC", "BMS")
    app.update(NOW, session)
    assert app.status is None
    assert app.render(NOW) == NO_DATA_FRAME


def test_render_returns_route_and_status():
    session = FakeSession([_board("On time")])
    app = UkTrainStatusApp("key", "VIC", "BMS")
    app.update(NOW, session)
    assert app.render(NOW) == AppFrame(
        icon=TRAIN_ICON,
        rows=[
            Text(x=18, y=16, text="VIC-BMS", color="#a0a0a0", size="small"),
            Text(x=20, y=24, text="GOOD", color="#3cff5a", size="large"),
        ],
    )


def test_second_update_within_refresh_interval_does_not_refetch():
    session = FakeSession([_board("On time")])
    app = UkTrainStatusApp("key", "VIC", "BMS")
    app.update(NOW, session)
    app.update(NOW + timedelta(seconds=5), session)
    assert len(session.calls) == 1


def test_update_after_refresh_interval_refetches():
    session = FakeSession([_board("On time"), _board("On time")])
    app = UkTrainStatusApp("key", "VIC", "BMS")
    app.update(NOW, session)
    app.update(NOW + timedelta(seconds=31), session)
    assert len(session.calls) == 2


def test_request_failure_keeps_previous_status():
    session = FakeSession([_board("On time"), ConnectionError("network down")])
    app = UkTrainStatusApp("key", "VIC", "BMS")
    app.update(NOW, session)
    app.update(NOW + timedelta(seconds=31), session)
    assert app.status == "GOOD"


def test_first_request_failure_keeps_placeholder():
    session = FakeSession([ConnectionError("network down")])
    app = UkTrainStatusApp("key", "VIC", "BMS")
    app.update(NOW, session)
    assert app.render(NOW) == NO_DATA_FRAME
