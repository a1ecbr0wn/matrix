from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

import pytest

from matrix_apps.apps.tube_station import TubeStationApp
from matrix_apps.apps.tube_status import LINE_COLORS
from matrix_apps.core.draw_commands import AppFrame, Icon, Text, text_pixel_width

NOW = datetime(2024, 1, 1, 9, 0, 0, tzinfo=dt_timezone.utc)
STATION = "940GZZLUSFS"
TUBE_ICON = Icon(x=8, y=2, name="tfl_roundel", color="#dc241f")
NO_DATA_FRAME = AppFrame(icon=TUBE_ICON, rows=[Text(x=8, y=16, text="NO TUBE DATA", color="#a0a0a0", size="small")])
DISTRICT_GREEN = "#00782a"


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

    # Same signature as adafruit_requests.Session.get: no params argument.
    def get(self, url):
        self.calls.append(url)
        response = self._responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response if isinstance(response, FakeResponse) else FakeResponse(response)


def _train(minutes, platform="Eastbound - Platform 1", line="district"):
    return {"lineId": line, "platformName": platform, "towards": "Check Front of Train", "timeToStation": minutes * 60}


def _app(**kwargs):
    settings = {"line_id": "district", "direction": "eastbound"}
    settings.update(kwargs)
    return TubeStationApp("key", STATION, settings["line_id"], settings["direction"], settings.get("label"))


def _updated(trains, **kwargs):
    app = _app(**kwargs)
    app.update(NOW, FakeSession([trains]))
    return app


def _texts(app):
    return [row.text for row in app.render(NOW).rows]


def test_render_before_first_update_shows_no_data_placeholder():
    assert _app().render(NOW) == NO_DATA_FRAME


def test_update_with_no_session_leaves_placeholder():
    app = _app()
    app.update(NOW, session=None)
    assert app.render(NOW) == NO_DATA_FRAME


def test_the_name_tells_the_directions_of_one_station_apart():
    assert _app().name == "tube_station_940GZZLUSFS_district_eastbound"
    assert _app(direction="westbound").name != _app().name


def test_request_url_names_the_station_and_carries_the_key():
    session = FakeSession([[]])
    _app().update(NOW, session)
    assert session.calls == ["https://api.tfl.gov.uk/StopPoint/940GZZLUSFS/Arrivals?app_key=key"]


def test_request_without_a_key_omits_the_parameter():
    session = FakeSession([[]])
    TubeStationApp(None, STATION, "district", "eastbound").update(NOW, session)
    assert session.calls == ["https://api.tfl.gov.uk/StopPoint/940GZZLUSFS/Arrivals"]


def test_only_the_line_and_platform_direction_are_kept():
    trains = [
        _train(2, "Westbound - Platform 2"),
        _train(3),
        _train(4, line="circle"),
        _train(5, "Eastbound - Platform 1", line="circle"),
        _train(6),
    ]
    assert _updated(trains).arrivals == [3, 6]


def test_direction_matching_ignores_case():
    trains = [_train(3, "EASTBOUND - Platform 1"), _train(4, "eastbound - platform 1")]
    assert _updated(trains, direction="Eastbound").arrivals == [3, 4]


def test_trains_are_sorted_and_the_four_soonest_kept():
    trains = [_train(m) for m in (15, 3, 40, 9, 23, 1)]
    assert _updated(trains).arrivals == [1, 3, 9, 15]


def test_minutes_are_rounded_from_seconds():
    trains = [{"lineId": "district", "platformName": "Eastbound - Platform 1", "timeToStation": 100}]
    assert _updated(trains).arrivals == [2]


def test_one_train_shows_the_label_small_over_its_minutes_large_in_the_line_colour():
    frame = _updated([_train(3)]).render(NOW)
    assert frame == AppFrame(
        icon=TUBE_ICON,
        rows=[
            Text(x=26, y=16, text="DIS", color=DISTRICT_GREEN, size="small"),
            Text(x=26, y=24, text="3M", color=DISTRICT_GREEN, size="large"),
        ],
    )


def test_later_trains_follow_the_soonest_on_the_large_row():
    frame = _updated([_train(m) for m in (3, 9, 15, 23, 40)]).render(NOW)
    assert frame == AppFrame(
        icon=TUBE_ICON,
        rows=[
            Text(x=26, y=16, text="DIS", color=DISTRICT_GREEN, size="small"),
            # Four trains would be 13 characters, wider than the strip, so the last is dropped.
            Text(x=5, y=24, text="3M 9M 15M", color=DISTRICT_GREEN, size="large"),
        ],
    )


def test_a_given_label_replaces_the_default():
    assert _texts(_updated([_train(3)], label="SFS")) == ["SFS", "3M"]


def test_a_station_name_fits_the_label_row_uncut():
    assert _texts(_updated([_train(3)], label="Southfields")) == ["Southfields", "3M"]


def test_a_label_is_cut_to_the_sixteen_characters_that_fit_the_strip():
    label = _texts(_updated([_train(3)], label="A" * 20))[0]
    assert label == "A" * 16
    assert text_pixel_width(label, "small") == 64


def test_trailing_trains_are_dropped_to_fit_the_strip():
    # Large text is 6 px a character, so 10 characters fit: "3M 12M 15M" is 10, "... 100M" is not.
    assert _texts(_updated([_train(m) for m in (3, 12, 15, 100)])) == ["DIS", "3M 12M 15M"]
    assert _texts(_updated([_train(m) for m in (3, 12, 150, 100)])) == ["DIS", "3M 12M"]


def test_the_soonest_train_is_always_shown_even_if_it_is_wide():
    assert _texts(_updated([_train(1000), _train(2000)])) == ["DIS", "1000M"]


def test_both_rows_use_the_line_colour_from_the_line_status_app():
    app = _updated([_train(3), _train(9)])
    assert [row.color for row in app.render(NOW).rows] == [LINE_COLORS["district"]] * 2


def test_the_northern_line_is_white_in_both_apps():
    assert LINE_COLORS["northern"] == "#ffffff"
    app = _updated(
        [_train(3, line="northern", platform="Northbound - Platform 1")], line_id="northern", direction="northbound"
    )
    assert [row.color for row in app.render(NOW).rows] == ["#ffffff", "#ffffff"]


def test_an_unknown_line_uses_the_default_colour():
    app = _updated([_train(3, line="foo"), _train(9, line="foo")], line_id="foo")
    assert [row.color for row in app.render(NOW).rows] == ["#a0a0a0", "#a0a0a0"]


def test_no_matching_train_shows_the_placeholder():
    assert _updated([_train(3, "Westbound - Platform 2")]).render(NOW) == NO_DATA_FRAME


def test_a_response_with_no_matching_train_replaces_earlier_trains():
    app = _app()
    app.update(NOW, FakeSession([[_train(3)]]))
    app.update(NOW + timedelta(seconds=31), FakeSession([[]]))
    assert app.render(NOW) == NO_DATA_FRAME


def test_a_non_200_keeps_the_previous_trains():
    app = _app()
    app.update(NOW, FakeSession([[_train(3)]]))
    app.update(NOW + timedelta(seconds=31), FakeSession([FakeResponse(None, status_code=503)]))
    assert app.arrivals == [3]


def test_a_failed_request_keeps_the_previous_trains():
    app = _app()
    app.update(NOW, FakeSession([[_train(3)]]))
    app.update(NOW + timedelta(seconds=31), FakeSession([ConnectionError("network down")]))
    assert app.arrivals == [3]


def test_a_failed_first_request_leaves_the_placeholder():
    app = _app()
    app.update(NOW, FakeSession([ConnectionError("network down")]))
    assert app.render(NOW) == NO_DATA_FRAME


def test_a_malformed_response_is_caught():
    app = _app()
    app.update(NOW, FakeSession([[{"lineId": "district", "platformName": "Eastbound - Platform 1"}]]))
    assert app.render(NOW) == NO_DATA_FRAME


def test_refetch_waits_for_the_refresh_interval():
    session = FakeSession([[_train(3)], [_train(4)]])
    app = _app()
    app.update(NOW, session)
    app.update(NOW + timedelta(seconds=29), session)
    assert len(session.calls) == 1
    app.update(NOW + timedelta(seconds=31), session)
    assert len(session.calls) == 2
    assert app.arrivals == [4]


def test_minutes_round_to_the_nearest_whole_minute():
    for seconds, minutes in [(20, 0), (89, 1), (91, 2), (155, 3)]:
        trains = [{"lineId": "district", "platformName": "Eastbound - Platform 1", "timeToStation": seconds}]
        assert _updated(trains).arrivals == [minutes], seconds


def test_a_train_with_no_platform_name_is_ignored():
    trains = [{"lineId": "district", "platformName": None, "timeToStation": 60}, _train(5)]
    assert _updated(trains).arrivals == [5]


def test_the_direction_must_start_the_platform_name():
    trains = [_train(3, "Platform 1 Eastbound"), _train(4)]
    assert _updated(trains).arrivals == [4]


def test_an_empty_label_gives_the_default():
    assert _app(label="").label == "DIS"


def test_an_empty_direction_is_rejected():
    with pytest.raises(ValueError, match="direction"):
        _app(direction="")


def test_a_non_string_platform_name_is_caught():
    app = _app()
    app.update(NOW, FakeSession([[{"lineId": "district", "platformName": 123, "timeToStation": 60}]]))
    assert app.render(NOW) == NO_DATA_FRAME


def test_a_null_body_is_caught():
    app = _app()
    app.update(NOW, FakeSession([None]))
    assert app.render(NOW) == NO_DATA_FRAME


def test_the_response_is_closed_even_when_the_status_is_not_200():
    closed = []

    class Tracked(FakeResponse):
        def close(self):
            closed.append(True)

    _app().update(NOW, FakeSession([Tracked(None, status_code=503)]))
    assert closed == [True]
