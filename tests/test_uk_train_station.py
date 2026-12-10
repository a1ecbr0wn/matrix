from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

import pytest

from matrix_apps.apps.uk_train_station import (
    CANCELLED_COLOR,
    LATE_COLOR,
    ON_TIME_COLOR,
    UkTrainStationApp,
    _minute_of_day,
    minutes_until,
)
from matrix_apps.core.draw_commands import AppFrame, Icon, Text, centered_x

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


def _service(std="09:07", etd="On time", destination="London Waterloo", cancelled=False):
    places = [] if destination is None else [{"locationName": destination, "crs": "WAT"}]
    return {"std": std, "etd": etd, "isCancelled": cancelled, "destination": places}


def _board(*services):
    return {"trainServices": list(services)}


def _app(to_station=None, api_key="key"):
    return UkTrainStationApp(api_key, "WIM", to_station)


def _updated(*services, to_station=None):
    app = _app(to_station)
    app.update(NOW, FakeSession([_board(*services)]))
    return app


def _rows(app):
    return app.render(NOW).rows


def test_the_name_has_the_station_and_the_destination_when_there_is_one():
    assert _app().name == "uk_train_station_WIM"
    assert _app("WAT").name == "uk_train_station_WIM_WAT"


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


def test_the_first_row_is_the_soonest_trains_minutes_and_destination_in_capitals():
    first = _rows(_updated(_service(std="09:07", destination="Ely")))[0]
    assert first == Text(x=centered_x("7M ELY", "large", 64), y=16, text="7M ELY", color=ON_TIME_COLOR, size="large")


def test_a_train_that_is_late_shows_the_minutes_to_its_expected_time_in_the_late_colour():
    first = _rows(_updated(_service(std="09:10", etd="09:12", destination="Ely")))[0]
    assert (first.text, first.color) == ("12M ELY", LATE_COLOR)


def test_a_train_expected_at_its_scheduled_time_is_on_time():
    first = _rows(_updated(_service(std="09:10", etd="09:10", destination="Ely")))[0]
    assert (first.text, first.color) == ("10M ELY", ON_TIME_COLOR)


def test_a_delayed_train_with_no_estimate_counts_to_its_scheduled_time_in_the_late_colour():
    first = _rows(_updated(_service(std="09:10", etd="Delayed", destination="Ely")))[0]
    assert (first.text, first.color) == ("10M ELY", LATE_COLOR)


def test_a_cancelled_train_counts_to_its_scheduled_time_and_shows_canc_in_the_cancelled_colour():
    first = _rows(_updated(_service(std="09:10", etd="Cancelled", destination="Ely")))[0]
    assert (first.text, first.color) == ("10M CANC ELY", CANCELLED_COLOR)


def test_a_train_flagged_cancelled_is_cancelled_whatever_its_estimate():
    first = _rows(_updated(_service(std="09:10", etd="On time", destination="Ely", cancelled=True)))[0]
    assert (first.text, first.color) == ("10M CANC ELY", CANCELLED_COLOR)


def test_a_service_without_the_cancelled_flag_is_not_cancelled():
    service = _service(destination="Ely")
    del service["isCancelled"]  # the board may leave it out when it is false
    assert _rows(_updated(service))[0].text == "7M ELY"


def test_a_service_without_a_destination_list_shows_the_minutes_alone():
    service = _service()
    del service["destination"]
    assert _rows(_updated(service))[0].text == "7M"


def test_the_first_destination_is_shown_for_a_train_with_several():
    service = _service(destination="Ely")
    service["destination"].append({"locationName": "Cambridge", "crs": "CBG"})
    assert _rows(_updated(service))[0].text == "7M ELY"


@pytest.mark.parametrize("destination", [None, ""])
def test_a_train_with_no_destination_shows_the_minutes_alone(destination):
    service = _service(destination=destination)
    if destination == "":
        service["destination"] = [{"locationName": ""}]
    assert _rows(_updated(service))[0].text == "7M"


def test_a_long_destination_starts_at_the_left_edge_for_the_scroll():
    first = _rows(_updated(_service(destination="London Waterloo")))[0]
    assert (first.text, first.x) == ("7M LONDON WATERLOO", 0)


def test_the_first_row_is_one_of_the_rows_the_cycler_waits_for():
    app = _updated(_service(destination="London Waterloo"))
    app.render(NOW)
    assert app.scrolling_done() is False


def test_there_is_no_second_row_without_a_later_train():
    assert len(_rows(_updated(_service()))) == 1


def test_the_second_row_lists_one_later_train():
    rows = _rows(_updated(_service(std="09:07"), _service(std="09:13")))
    assert rows[1] == Text(x=centered_x("THEN 13M", "small", 64), y=25, text="THEN 13M", color="#a0a0a0", size="small")


def test_the_second_row_lists_two_later_trains_with_their_minutes_to_the_expected_times():
    rows = _rows(_updated(_service(std="09:07"), _service(std="09:10", etd="09:13"), _service(std="09:14")))
    assert rows[1] == Text(
        x=centered_x("THEN 13M,14M", "small", 64), y=25, text="THEN 13M,14M", color="#a0a0a0", size="small"
    )


def test_only_the_three_soonest_trains_are_kept():
    rows = _rows(_updated(_service(std="09:07"), _service(std="09:10"), _service(std="09:14"), _service(std="09:17")))
    assert rows[1].text == "THEN 10M,14M"


def test_the_trains_come_in_the_order_the_board_gives_them():
    rows = _rows(_updated(_service(std="09:14", destination="Ely"), _service(std="09:07")))
    assert (rows[0].text, rows[1].text) == ("14M ELY", "THEN 7M")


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
    assert _rows(app)[0].text == "7M ELY"


def test_a_failed_request_keeps_the_previous_trains():
    app = _app()
    app.update(NOW, FakeSession([_board(_service(destination="Ely"))]))
    app.update(NOW + timedelta(seconds=31), FakeSession([ConnectionError("network down")]))
    assert _rows(app)[0].text == "7M ELY"


def test_the_first_request_failing_keeps_the_placeholder():
    app = _app()
    app.update(NOW, FakeSession([ConnectionError("network down")]))
    assert app.render(NOW) == NO_DATA_FRAME


def test_a_malformed_service_is_caught_and_keeps_the_previous_trains():
    app = _app()
    app.update(NOW, FakeSession([_board(_service(destination="Ely"))]))
    app.update(NOW + timedelta(seconds=31), FakeSession([_board({"std": "09:07"})]))
    assert _rows(app)[0].text == "7M ELY"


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


def test_the_countdown_follows_the_clock_without_a_new_fetch():
    app = _updated(_service(std="09:07", destination="Ely"))
    assert app.render(NOW + timedelta(minutes=3)).rows[0].text == "4M ELY"


def test_the_countdown_does_not_go_below_zero_for_a_train_that_has_gone():
    app = _updated(_service(std="09:02", destination="Ely"))
    assert app.render(NOW + timedelta(minutes=4)).rows[0].text == "0M ELY"


def test_the_countdown_crosses_midnight():
    now = NOW.replace(hour=23, minute=58)
    app = _app()
    app.update(now, FakeSession([_board(_service(std="00:05", destination="Ely"))]))
    assert app.render(now).rows[0].text == "7M ELY"


def test_the_countdown_is_in_uk_time_in_summer():
    now = NOW.replace(month=6, hour=8)  # 09:00 in London
    app = _app()
    app.update(now, FakeSession([_board(_service(std="09:07", destination="Ely"))]))
    assert app.render(now).rows[0].text == "7M ELY"


def test_an_estimate_that_is_not_a_time_counts_to_the_scheduled_time_in_the_late_colour():
    first = _rows(_updated(_service(std="09:10", etd="No report", destination="Ely")))[0]
    assert (first.text, first.color) == ("10M ELY", LATE_COLOR)


# --- the countdown itself


@pytest.mark.parametrize("text", ["7M", "9:07", "24:00", "09:60", "99:99", " 9:07", "+9:07", "09-07", ""])
def test_a_time_that_is_not_a_time_of_day_is_refused(text):
    with pytest.raises(ValueError):
        _minute_of_day(text)


def test_a_time_of_day_is_the_minutes_since_midnight():
    assert (_minute_of_day("00:00"), _minute_of_day("09:07"), _minute_of_day("23:59")) == (0, 547, 1439)


@pytest.mark.parametrize(
    ("due", "expected"),
    [
        ("09:07", 7),  # ahead
        ("09:00", 0),  # now
        ("08:59", 0),  # a train that has just left
        ("23:58", 0),  # one that left at 23:58 the evening before
        ("20:59", 719),  # just under twelve hours ahead
        ("21:01", 0),  # just under twelve hours ago
    ],
)
def test_minutes_until_counts_forward_and_stops_at_zero(due, expected):
    assert minutes_until(_minute_of_day(due), NOW) == expected


def test_minutes_until_counts_across_midnight_from_the_evening_before_and_from_the_morning_after():
    late = NOW.replace(hour=23, minute=50)
    assert minutes_until(_minute_of_day("00:05"), late) == 15
    assert minutes_until(_minute_of_day("23:55"), late) == 5
    early = NOW.replace(hour=0, minute=2)
    assert minutes_until(_minute_of_day("23:58"), early) == 0


def test_minutes_until_ignores_the_seconds():
    assert minutes_until(_minute_of_day("09:01"), NOW.replace(second=59)) == 1


def test_minutes_until_uses_the_uk_date_when_it_differs_from_utc():
    now = NOW.replace(month=6, hour=23, minute=30)  # 00:30 the next day in London
    assert minutes_until(_minute_of_day("00:45"), now) == 15


# --- one bad train, and a board that goes stale


def test_a_train_with_a_scheduled_time_that_is_not_a_time_is_skipped_and_the_rest_are_kept():
    rows = _rows(_updated(_service(std="soon"), _service(std="09:07", destination="Ely")))
    assert rows[0].text == "7M ELY"


def test_a_board_of_nothing_but_bad_trains_shows_the_placeholder():
    assert _updated(_service(std="soon")).render(NOW) == NO_DATA_FRAME


def test_the_last_board_is_kept_for_a_few_minutes_when_fetches_fail():
    app = _updated(_service(std="09:07", destination="Ely"))
    assert app.render(NOW + timedelta(minutes=4)).rows[0].text == "3M ELY"


def test_a_board_that_has_not_been_refreshed_for_too_long_becomes_the_placeholder():
    app = _updated(_service(std="09:07", destination="Ely"))
    assert app.render(NOW + timedelta(minutes=6)) == NO_DATA_FRAME


# --- malformed services and stale boards, more closely


@pytest.mark.parametrize("etd", [None, ""])
def test_a_service_with_an_empty_estimate_is_treated_as_an_estimate_that_is_not_a_time(etd):
    first = _rows(_updated(_service(std="09:07", etd=etd, destination="Ely")))[0]
    assert (first.text, first.color) == ("7M ELY", LATE_COLOR)


def test_a_service_missing_a_field_is_skipped_and_the_rest_are_shown():
    broken = _service(std="09:03")
    del broken["etd"]
    rows = _rows(_updated(broken, _service(std="09:07", destination="Ely")))
    assert rows[0].text == "7M ELY"


def test_skipped_services_do_not_count_towards_the_trains_kept():
    services = [_service(std="soon")] + [_service(std=f"09:{10 + n}") for n in range(4)]
    rows = _rows(_updated(*services))
    assert rows[1].text == "THEN 11M,12M"


def test_a_board_of_nothing_but_malformed_services_keeps_the_previous_trains():
    app = _updated(_service(std="09:07", destination="Ely"))
    app.update(NOW + timedelta(seconds=31), FakeSession([_board(_service(std="soon"))]))
    assert _rows(app)[0].text == "7M ELY"


def test_a_board_with_no_services_at_all_clears_the_trains():
    app = _updated(_service(std="09:07", destination="Ely"))
    app.update(NOW + timedelta(seconds=31), FakeSession([_board()]))
    assert app.render(NOW + timedelta(seconds=31)) == NO_DATA_FRAME


def test_a_board_is_still_shown_at_exactly_the_stale_limit_and_not_after():
    app = _updated(_service(std="09:20", destination="Ely"))
    assert app.render(NOW + timedelta(minutes=5)).rows[0].text == "15M ELY"
    assert app.render(NOW + timedelta(minutes=5, seconds=1)) == NO_DATA_FRAME


def test_a_failed_fetch_does_not_make_the_old_board_look_fresh():
    app = _updated(_service(std="09:20", destination="Ely"))
    app.update(NOW + timedelta(minutes=4), FakeSession([ConnectionError("network down")]))
    assert app.render(NOW + timedelta(minutes=6)) == NO_DATA_FRAME


def test_a_good_fetch_after_a_stale_spell_brings_the_trains_back():
    app = _updated(_service(std="09:20", destination="Ely"))
    later = NOW + timedelta(minutes=10)
    assert app.render(later) == NO_DATA_FRAME
    app.update(later, FakeSession([_board(_service(std="09:15", destination="Ely"))]))
    assert app.render(later).rows[0].text == "5M ELY"


def test_rendering_with_trains_set_by_hand_and_no_fetch_time_shows_the_placeholder():
    app = _app()
    app.trains = [(547, "on time", "ELY")]
    assert app.render(NOW) == NO_DATA_FRAME
