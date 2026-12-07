from datetime import datetime, timedelta, timezone as dt_timezone

import pytest

from matrix_apps.apps.train_station import CANCELLED_COLOR, LATE_COLOR, ON_TIME_COLOR, TrainStationApp
from matrix_apps.core.draw_commands import AppFrame, Icon, Text

NOW = datetime(2024, 1, 1, 9, 0, 0, tzinfo=dt_timezone.utc)
BOARD_URL = "https://api1.raildata.org.uk/1010-live-departure-board-dep1_2/LDBWS/api/20220120/GetDepartureBoard/WIM"
TRAIN_ICON = Icon(x=8, y=5, name="train", color="#a0a0a0")
NO_DATA_FRAME = AppFrame(icon=TRAIN_ICON, rows=[Text(x=6, y=16, text="NO TRAIN DATA", color="#a0a0a0", size="small")])


class FakeResponse:
    def __init__(self, data, status_code=200):
        self._data = data
        self.status_code = status_code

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
        return response if isinstance(response, FakeResponse) else FakeResponse(response)


def _service(std="17:40", etd="On time", destination="London Waterloo", cancelled=False):
    places = [] if destination is None else [{"locationName": destination, "crs": "WAT"}]
    return {"std": std, "etd": etd, "isCancelled": cancelled, "destination": places}


def _board(*services):
    return {"trainServices": list(services)}


def _app(to_station=None, api_key="key"):
    return TrainStationApp(api_key, "WIM", to_station)


def _updated(*services, to_station=None):
    app = _app(to_station)
    app.update(NOW, FakeSession([_board(*services)]))
    return app


def _rows(app):
    return app.render(NOW).rows


def test_the_name_has_the_station_and_the_destination_when_there_is_one():
    assert _app().name == "train_station_WIM"
    assert _app("WAT").name == "train_station_WIM_WAT"


def test_render_before_first_update_shows_no_data_placeholder():
    assert _app().render(NOW) == NO_DATA_FRAME


def test_update_with_no_session_leaves_placeholder():
    app = _app()
    app.update(NOW, session=None)
    assert app.render(NOW) == NO_DATA_FRAME


def test_the_request_asks_for_three_rows_from_the_station():
    session = FakeSession([_board(_service())])
    _app().update(NOW, session)
    assert session.calls == [BOARD_URL + "?numRows=3"]


def test_the_request_filters_to_the_destination_when_there_is_one():
    session = FakeSession([_board(_service())])
    _app("WAT").update(NOW, session)
    assert session.calls == [BOARD_URL + "?filterCrs=WAT&filterType=to&numRows=3"]


def test_the_api_key_is_sent_in_the_x_apikey_header_not_the_url():
    session = FakeSession([_board(_service())])
    _app(api_key="secret-key").update(NOW, session)
    assert session.headers == [{"x-apikey": "secret-key"}]
    assert "secret-key" not in session.calls[0]


def test_no_header_is_sent_without_a_key():
    session = FakeSession([_board(_service())])
    _app(api_key=None).update(NOW, session)
    assert session.headers == [{}]


def test_the_first_row_is_the_soonest_trains_time_and_destination_in_capitals():
    first = _rows(_updated(_service(std="17:40", destination="Ely")))[0]
    assert first == Text(x=5, y=16, text="17:40 ELY", color=ON_TIME_COLOR, size="large")


def test_a_train_that_is_late_shows_its_expected_time_in_the_late_colour():
    first = _rows(_updated(_service(std="17:43", etd="17:45", destination="Ely")))[0]
    assert (first.text, first.color) == ("17:45 ELY", LATE_COLOR)


def test_a_train_expected_at_its_scheduled_time_is_on_time():
    first = _rows(_updated(_service(std="17:43", etd="17:43", destination="Ely")))[0]
    assert (first.text, first.color) == ("17:43 ELY", ON_TIME_COLOR)


def test_a_delayed_train_with_no_estimate_shows_its_scheduled_time_in_the_late_colour():
    first = _rows(_updated(_service(std="17:43", etd="Delayed", destination="Ely")))[0]
    assert (first.text, first.color) == ("17:43 ELY", LATE_COLOR)


def test_a_cancelled_train_shows_its_scheduled_time_and_canc_in_the_cancelled_colour():
    first = _rows(_updated(_service(std="17:43", etd="Cancelled", destination="Ely")))[0]
    assert (first.text, first.color) == ("17:43 CANC ELY", CANCELLED_COLOR)


def test_a_train_flagged_cancelled_is_cancelled_whatever_its_estimate():
    first = _rows(_updated(_service(std="17:43", etd="On time", destination="Ely", cancelled=True)))[0]
    assert (first.text, first.color) == ("17:43 CANC ELY", CANCELLED_COLOR)


def test_a_service_without_the_cancelled_flag_is_not_cancelled():
    service = _service(destination="Ely")
    del service["isCancelled"]  # the board may leave it out when it is false
    assert _rows(_updated(service))[0].text == "17:40 ELY"


def test_a_service_without_a_destination_list_shows_the_time_alone():
    service = _service()
    del service["destination"]
    assert _rows(_updated(service))[0].text == "17:40"


def test_the_first_destination_is_shown_for_a_train_with_several():
    service = _service(destination="Ely")
    service["destination"].append({"locationName": "Cambridge", "crs": "CBG"})
    assert _rows(_updated(service))[0].text == "17:40 ELY"


@pytest.mark.parametrize("destination", [None, ""])
def test_a_train_with_no_destination_shows_the_time_alone(destination):
    service = _service(destination=destination)
    if destination == "":
        service["destination"] = [{"locationName": ""}]
    assert _rows(_updated(service))[0].text == "17:40"


def test_a_long_destination_starts_at_the_left_edge_for_the_scroll():
    first = _rows(_updated(_service(destination="London Waterloo")))[0]
    assert (first.text, first.x) == ("17:40 LONDON WATERLOO", 0)


def test_the_first_row_is_one_of_the_rows_the_cycler_waits_for():
    app = _updated(_service(destination="London Waterloo"))
    app.render(NOW)
    assert app.scrolling_done() is False


def test_there_is_no_second_row_without_a_later_train():
    assert len(_rows(_updated(_service()))) == 1


def test_the_second_row_lists_one_later_train():
    rows = _rows(_updated(_service(std="17:40"), _service(std="17:46")))
    assert rows[1] == Text(x=12, y=25, text="THEN 17:46", color="#a0a0a0", size="small")


def test_the_second_row_lists_two_later_trains_with_their_expected_times():
    rows = _rows(_updated(_service(std="17:40"), _service(std="17:43", etd="17:46"), _service(std="17:47")))
    assert rows[1] == Text(x=0, y=25, text="THEN 17:46,17:47", color="#a0a0a0", size="small")


def test_only_the_three_soonest_trains_are_kept():
    rows = _rows(_updated(_service(std="17:40"), _service(std="17:43"), _service(std="17:47"), _service(std="17:50")))
    assert rows[1].text == "THEN 17:43,17:47"


def test_the_trains_come_in_the_order_the_board_gives_them():
    rows = _rows(_updated(_service(std="17:47", destination="Ely"), _service(std="17:40")))
    assert (rows[0].text, rows[1].text) == ("17:47 ELY", "THEN 17:40")


def test_a_board_with_no_trains_shows_the_placeholder():
    assert _updated().render(NOW) == NO_DATA_FRAME


def test_a_response_without_train_services_shows_the_placeholder():
    app = _app()
    app.update(NOW, FakeSession([{}]))
    assert app.render(NOW) == NO_DATA_FRAME


def test_a_response_that_is_not_a_success_keeps_the_previous_trains():
    app = _app()
    app.update(NOW, FakeSession([_board(_service(destination="Ely"))]))
    app.update(NOW + timedelta(seconds=31), FakeSession([FakeResponse(None, status_code=401)]))
    assert _rows(app)[0].text == "17:40 ELY"


def test_a_failed_request_keeps_the_previous_trains():
    app = _app()
    app.update(NOW, FakeSession([_board(_service(destination="Ely"))]))
    app.update(NOW + timedelta(seconds=31), FakeSession([ConnectionError("network down")]))
    assert _rows(app)[0].text == "17:40 ELY"


def test_the_first_request_failing_keeps_the_placeholder():
    app = _app()
    app.update(NOW, FakeSession([ConnectionError("network down")]))
    assert app.render(NOW) == NO_DATA_FRAME


def test_a_malformed_service_is_caught_and_keeps_the_previous_trains():
    app = _app()
    app.update(NOW, FakeSession([_board(_service(destination="Ely"))]))
    app.update(NOW + timedelta(seconds=31), FakeSession([_board({"std": "17:40"})]))
    assert _rows(app)[0].text == "17:40 ELY"


def test_a_second_update_within_the_refresh_interval_does_not_refetch():
    session = FakeSession([_board(_service())])
    app = _app()
    app.update(NOW, session)
    app.update(NOW + timedelta(seconds=5), session)
    assert len(session.calls) == 1


def test_an_update_after_the_refresh_interval_refetches():
    session = FakeSession([_board(_service()), _board(_service())])
    app = _app()
    app.update(NOW, session)
    app.update(NOW + timedelta(seconds=31), session)
    assert len(session.calls) == 2
