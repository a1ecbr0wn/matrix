from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

from matrix_apps.apps.bus import BusApp
from matrix_apps.core.draw_commands import AppFrame, Icon, Text

NOW = datetime(2024, 1, 1, 9, 0, 0, tzinfo=dt_timezone.utc)
BUS_ICON = Icon(x=9, y=4, name="bus", color="#e1251b")
# "NO BUS DATA" is 44px in the small font — fits the 64px strip, renders
# statically centered; the bus icon stays visible while data is missing.
NO_DATA_FRAME = AppFrame(icon=BUS_ICON, rows=[Text(x=10, y=16, text="NO BUS DATA", color="#a0a0a0", size="small")])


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

    # Same signature as adafruit_requests.Session.get: no params argument.
    def get(self, url):
        self.calls.append(url)
        response = self._responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return FakeResponse(response)


TFL_RESPONSE = [
    {"lineName": "94", "timeToStation": 180, "destinationName": "Acton"},
    {"lineName": "148", "timeToStation": 420, "destinationName": "White City"},
    {"lineName": "94", "timeToStation": 900, "destinationName": "Acton"},
]


def test_render_before_first_update_shows_no_data_placeholder():
    app = BusApp("key", "490010xxx", "94")
    assert app.render(NOW) == NO_DATA_FRAME


def test_update_with_no_session_leaves_placeholder():
    app = BusApp("key", "490010xxx", "94")
    app.update(NOW, session=None)
    assert app.render(NOW) == NO_DATA_FRAME


def test_update_keeps_the_four_soonest_arrivals_sorted():
    session = FakeSession([TFL_RESPONSE])
    app = BusApp("key", "490010xxx", "94")
    app.update(NOW, session)
    assert app.arrivals == [("94", 3), ("148", 7), ("94", 15)]
    assert session.calls == ["https://api.tfl.gov.uk/Line/94/Arrivals/490010xxx?app_key=key"]


def test_update_without_api_key_omits_the_key_parameter():
    session = FakeSession([TFL_RESPONSE])
    app = BusApp(None, "490010xxx", "94")
    app.update(NOW, session)
    assert session.calls == ["https://api.tfl.gov.uk/Line/94/Arrivals/490010xxx"]


def test_render_returns_one_row_per_arrival():
    session = FakeSession([TFL_RESPONSE])
    app = BusApp("key", "490010xxx", "94")
    app.update(NOW, session)
    assert app.render(NOW) == AppFrame(
        icon=BUS_ICON,
        rows=[
            Text(x=17, y=16, text="94 3M", color="#ffffff", size="large"),
            Text(x=10, y=25, text="THEN 7M,15M", color="#e1251b", size="small"),
        ],
    )


def test_fewer_than_two_predictions_renders_only_what_is_available():
    session = FakeSession([[{"lineName": "94", "timeToStation": 60, "destinationName": "Acton"}]])
    app = BusApp("key", "490010xxx", "94")
    app.update(NOW, session)
    assert app.arrivals == [("94", 1)]
    assert app.render(NOW) == AppFrame(
        icon=BUS_ICON,
        rows=[Text(x=17, y=16, text="94 1M", color="#ffffff", size="large")],
    )


def test_empty_predictions_shows_placeholder():
    session = FakeSession([[]])
    app = BusApp("key", "490010xxx", "94")
    app.update(NOW, session)
    assert app.arrivals == []
    assert app.render(NOW) == NO_DATA_FRAME


def test_second_update_within_refresh_interval_does_not_refetch():
    session = FakeSession([TFL_RESPONSE])
    app = BusApp("key", "490010xxx", "94")
    app.update(NOW, session)
    app.update(NOW + timedelta(seconds=5), session)
    assert len(session.calls) == 1


def test_update_after_refresh_interval_refetches():
    session = FakeSession([TFL_RESPONSE, TFL_RESPONSE])
    app = BusApp("key", "490010xxx", "94")
    app.update(NOW, session)
    app.update(NOW + timedelta(seconds=31), session)
    assert len(session.calls) == 2


def test_request_failure_keeps_previous_arrivals():
    session = FakeSession([TFL_RESPONSE, ConnectionError("network down")])
    app = BusApp("key", "490010xxx", "94")
    app.update(NOW, session)
    app.update(NOW + timedelta(seconds=31), session)
    assert app.arrivals == [("94", 3), ("148", 7), ("94", 15)]


def test_first_request_failure_keeps_placeholder():
    session = FakeSession([ConnectionError("network down")])
    app = BusApp("key", "490010xxx", "94")
    app.update(NOW, session)
    assert app.render(NOW) == NO_DATA_FRAME


def test_line_given_as_a_number_in_config_is_used_in_the_request():
    session = FakeSession([TFL_RESPONSE])
    app = BusApp("key", "490016256S", 493)
    app.update(NOW, session)
    assert session.calls == ["https://api.tfl.gov.uk/Line/493/Arrivals/490016256S?app_key=key"]


def test_entries_for_the_same_stop_and_different_lines_have_different_names():
    assert BusApp("key", "490010xxx", "94").name != BusApp("key", "490010xxx", "148").name


def test_line_with_no_arrivals_shows_the_no_data_placeholder():
    session = FakeSession([[]])
    app = BusApp("key", "490010xxx", "94")
    app.update(NOW, session)
    assert app.render(NOW) == NO_DATA_FRAME


def _prediction(bearing, seconds=180, line="493"):
    return {"lineName": line, "timeToStation": seconds, "destinationName": "Richmond", "bearing": bearing}


def test_direction_is_added_in_brackets_from_the_bearing():
    # The two bearings TfL returned for stop 490016256S (182) and 490016260N (16).
    for bearing, letter in [
        ("182", "S"),
        ("16", "N"),
        ("90", "E"),
        ("270", "W"),
        ("359", "N"),
        ("44", "N"),
        ("45", "E"),
    ]:
        app = BusApp("key", "490010xxx", "493")
        app.update(NOW, FakeSession([[_prediction(bearing)]]))
        assert app.arrivals == [("493(%s)" % letter, 3)], bearing


def test_direction_shows_on_both_rows():
    app = BusApp("key", "490010xxx", "493")
    app.update(NOW, FakeSession([[_prediction("16", 180), _prediction("16", 420)]]))
    texts = [row.text for row in app.render(NOW).rows]
    assert texts == ["493(N) 3M", "THEN 7M"]


def test_missing_or_unusable_bearing_leaves_the_line_unchanged():
    for bearing in [None, "null", "", "north"]:
        app = BusApp("key", "490010xxx", "493")
        app.update(NOW, FakeSession([[_prediction(bearing)]]))
        assert app.arrivals == [("493", 3)], bearing


def _frame_texts(minutes):
    app = BusApp("key", "490010xxx", "493")
    app.update(NOW, FakeSession([[_prediction("16", m * 60) for m in minutes]]))
    return [row.text for row in app.render(NOW).rows]


def test_second_row_lists_the_next_arrivals_without_the_line():
    assert _frame_texts([3, 8, 10, 23]) == ["493(N) 3M", "THEN 8M,10M,23M"]


def test_only_the_next_three_arrivals_are_listed():
    assert _frame_texts([1, 2, 3, 4, 5, 6]) == ["493(N) 1M", "THEN 2M,3M,4M"]


def test_second_row_drops_trailing_arrivals_that_would_not_fit_the_strip():
    # The small font is 4px a character on a 64px strip, so 16 characters at most.
    assert _frame_texts([3, 12, 15, 100]) == ["493(N) 3M", "THEN 12M,15M"]
    texts = _frame_texts([3, 20, 30, 40])
    assert texts[1] == "THEN 20M,30M,40M" and len(texts[1]) * 4 <= 64
