from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

from matrix_apps.apps.tube_status import TubeStatusApp
from matrix_apps.core.draw_commands import AppFrame, Icon, Text

NOW = datetime(2024, 1, 1, 9, 0, 0, tzinfo=dt_timezone.utc)
# The roundel's ring/bar colours come from ICON_PALETTES in core.pixel_icons,
# not the Icon command's tint.
TUBE_ICON = Icon(x=8, y=2, name="tfl_roundel", color="#dc241f")
# "NO TUBE DATA" is 48px in the small font — fits the 64px strip, renders
# statically centered; the roundel stays visible while data is missing.
NO_DATA_FRAME = AppFrame(icon=TUBE_ICON, rows=[Text(x=8, y=16, text="NO TUBE DATA", color="#a0a0a0", size="small")])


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


def _line(*descriptions):
    return [
        {
            "name": "District",
            "lineStatuses": [
                {"statusSeverity": 10 - i, "statusSeverityDescription": desc} for i, desc in enumerate(descriptions)
            ],
        }
    ]


def test_render_before_first_update_shows_no_data_placeholder():
    app = TubeStatusApp("key", "district")
    assert app.render(NOW) == NO_DATA_FRAME


def test_update_with_no_session_leaves_placeholder():
    app = TubeStatusApp("key", "district")
    app.update(NOW, session=None)
    assert app.render(NOW) == NO_DATA_FRAME


def test_good_service_maps_to_good():
    session = FakeSession([_line("Good Service")])
    app = TubeStatusApp("key", "district")
    app.update(NOW, session)
    assert app.status == "GOOD"
    assert session.calls == ["https://api.tfl.gov.uk/Line/district/Status?app_key=key"]


def test_update_without_api_key_omits_the_key_parameter():
    session = FakeSession([_line("Good Service")])
    app = TubeStatusApp(None, "district")
    app.update(NOW, session)
    assert session.calls == ["https://api.tfl.gov.uk/Line/district/Status"]


def test_minor_delays_maps_to_minor():
    session = FakeSession([_line("Minor Delays")])
    app = TubeStatusApp("key", "district")
    app.update(NOW, session)
    assert app.status == "MINOR"


def test_severe_delays_maps_to_severe():
    session = FakeSession([_line("Severe Delays")])
    app = TubeStatusApp("key", "district")
    app.update(NOW, session)
    assert app.status == "SEVERE"


def test_unrecognized_description_falls_back_to_severe():
    session = FakeSession([_line("Part Suspended")])
    app = TubeStatusApp("key", "district")
    app.update(NOW, session)
    assert app.status == "SEVERE"


def test_worst_of_multiple_statuses_is_used():
    # Good Service (severity 10) alongside a planned closure notice (severity 9,
    # more severe) — should report the worse one, not just the first entry.
    session = FakeSession([_line("Good Service", "Minor Delays")])
    app = TubeStatusApp("key", "district")
    app.update(NOW, session)
    assert app.status == "MINOR"


def test_render_returns_line_and_status():
    session = FakeSession([_line("Good Service")])
    app = TubeStatusApp("key", "central")
    app.update(NOW, session)
    assert app.render(NOW) == AppFrame(
        icon=TUBE_ICON,
        rows=[
            Text(x=18, y=16, text="central", color="#e32017", size="small"),
            Text(x=20, y=24, text="GOOD", color="#3cff5a", size="large"),
        ],
    )


def test_the_northern_line_name_is_white_not_black():
    app = TubeStatusApp("key", "northern")
    app.update(NOW, FakeSession([_line("Good Service")]))
    assert app.render(NOW).rows[0].color == "#ffffff"


def test_long_line_id_fits_the_full_width_row_untruncated():
    # "metropolitan" (12 chars, 48px small) fits the 64px bottom strip — the
    # old 7-char clamp for the 32px half-panel is gone.
    session = FakeSession([_line("Good Service")])
    app = TubeStatusApp("key", "metropolitan")
    app.update(NOW, session)
    assert app.render(NOW).rows[0] == Text(x=8, y=16, text="metropolitan", color="#9b0056", size="small")


def test_second_update_within_refresh_interval_does_not_refetch():
    session = FakeSession([_line("Good Service")])
    app = TubeStatusApp("key", "district")
    app.update(NOW, session)
    app.update(NOW + timedelta(seconds=5), session)
    assert len(session.calls) == 1


def test_update_after_refresh_interval_refetches():
    session = FakeSession([_line("Good Service"), _line("Good Service")])
    app = TubeStatusApp("key", "district")
    app.update(NOW, session)
    app.update(NOW + timedelta(seconds=31), session)
    assert len(session.calls) == 2


def test_request_failure_keeps_previous_status():
    session = FakeSession([_line("Good Service"), ConnectionError("network down")])
    app = TubeStatusApp("key", "district")
    app.update(NOW, session)
    app.update(NOW + timedelta(seconds=31), session)
    assert app.status == "GOOD"


def test_first_request_failure_keeps_placeholder():
    session = FakeSession([ConnectionError("network down")])
    app = TubeStatusApp("key", "district")
    app.update(NOW, session)
    assert app.render(NOW) == NO_DATA_FRAME
