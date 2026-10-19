from datetime import datetime, timedelta, timezone as dt_timezone

from matrix_apps.apps.football import FootballApp
from matrix_apps.core.draw_commands import EMPTY_FRAME, Icon, Text

NOW = datetime(2024, 1, 1, 9, 0, 0, tzinfo=dt_timezone.utc)  # a Monday
KICKOFF = "2024-01-06T15:00:00+00:00"  # the Saturday five days later
KICKOFF_UTC = datetime(2024, 1, 6, 15, 0, 0, tzinfo=dt_timezone.utc)

FOOTBALL_ICON = Icon(x=11, y=3, name="football", color="#3cff5a")


class FakeResponse:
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

    def get(self, url, params=None, headers=None):
        self.calls.append((url, params, headers))
        response = self._responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return FakeResponse(response)


def _fixture(fixture_id, status, home_id=1, home_name="AFC Wimbledon", away_id=2, away_name="Bristol Rovers",
             home_goals=None, away_goals=None, date=KICKOFF):
    return {
        "response": [
            {
                "fixture": {"id": fixture_id, "status": {"short": status}, "date": date},
                "teams": {
                    "home": {"id": home_id, "name": home_name},
                    "away": {"id": away_id, "name": away_name},
                },
                "goals": {"home": home_goals, "away": away_goals},
            }
        ]
    }


def _app_showing(status, local_tz=None, **kwargs):
    session = FakeSession([_fixture(100, status, **kwargs)])
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon", local_tz=local_tz)
    app.update(NOW, session)
    return app


def test_app_is_hidden_before_first_update():
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    assert app.has_content(NOW) is False
    assert app.render(NOW) == EMPTY_FRAME


def test_update_with_no_session_leaves_app_hidden():
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    app.update(NOW, session=None)
    assert app.has_content(NOW) is False


def test_match_row_names_both_teams():
    app = _app_showing("NS")
    assert app.match == "AFC WIMBLEDON VS BRISTOL ROVERS"
    match_row = app.render(NOW).rows[0]
    assert match_row.text == "AFC WIMBLEDON VS BRISTOL ROVERS"
    assert match_row.size == "small"
    assert match_row.y == 16
    # 31 chars * 4px = 124px, wider than the 64px strip — scrolls in from the edge.
    assert match_row.x == 64


def test_upcoming_fixture_shows_weekday_and_kickoff_time():
    app = _app_showing("NS")
    assert app.render(NOW).rows[1] == Text(x=5, y=24, text="SAT 15:00", color="#3cff5a", size="large")


def test_distant_fixture_shows_calendar_date_instead_of_weekday():
    app = _app_showing("NS", date="2024-01-20T15:00:00+00:00")
    assert app.render(NOW).rows[1].text == "20/01 15:00"


def test_kickoff_offset_is_normalised_to_utc():
    # 19:45 at UTC+01:00 is 18:45 UTC.
    app = _app_showing("NS", date="2024-01-06T19:45:00+01:00")
    assert app.kickoff_utc == datetime(2024, 1, 6, 18, 45, tzinfo=dt_timezone.utc)
    assert app.render(NOW).rows[1].text == "SAT 18:45"


def test_kickoff_is_shown_in_the_displays_timezone():
    # 18:45 UTC in January is 13:45 in New York (EST, UTC-5).
    app = _app_showing("NS", local_tz="America/New_York", date="2024-01-06T18:45:00+00:00")
    assert app.render(NOW).rows[1].text == "SAT 13:45"


def test_kickoff_timezone_can_shift_the_weekday():
    # 00:30 UTC Sunday is still Saturday evening in New York.
    app = _app_showing("NS", local_tz="America/New_York", date="2024-01-07T00:30:00+00:00")
    assert app.render(NOW).rows[1].text == "SAT 19:30"


def test_live_match_shows_score():
    app = _app_showing("1H", home_goals=1, away_goals=0)
    assert app.render(NOW).rows[1] == Text(x=23, y=24, text="1-0", color="#3cff5a", size="large")


def test_no_goals_yet_renders_zero_zero():
    app = _app_showing("1H", home_goals=None, away_goals=None)
    assert app.render(NOW).rows[1].text == "0-0"


def test_finished_match_shows_result():
    app = _app_showing("FT", home_goals=2, away_goals=1)
    assert app.render(KICKOFF_UTC + timedelta(hours=2)).rows[1].text == "FINISHED : 2-1"


def test_finished_result_still_shown_just_inside_the_linger_window():
    app = _app_showing("FT", home_goals=2, away_goals=1)
    assert app.render(KICKOFF_UTC + timedelta(hours=47)).rows[1].text == "FINISHED : 2-1"


def test_app_renders_nothing_once_the_result_has_gone_stale():
    app = _app_showing("FT", home_goals=2, away_goals=1)
    assert app.render(KICKOFF_UTC + timedelta(hours=49)) == EMPTY_FRAME


def test_no_upcoming_fixture_drops_the_app_from_the_cycle():
    session = FakeSession([{"response": []}])
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    app.update(NOW, session)
    assert app.no_fixtures is True
    assert app.has_content(NOW) is False


def test_no_upcoming_fixture_forgets_the_previous_one():
    session = FakeSession([_fixture(100, "FT", home_goals=2, away_goals=1), {"response": []}])
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    app.update(NOW, session)
    app.update(NOW + timedelta(minutes=6), session)
    assert app.match is None
    assert app.status is None


def test_failing_fetch_leaves_the_app_hidden():
    session = FakeSession([ConnectionError("network down")])
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    app.update(NOW, session)
    assert app.has_content(NOW) is False


def test_upcoming_and_live_fixtures_keep_their_slot():
    assert _app_showing("NS").has_content(NOW) is True
    assert _app_showing("1H", home_goals=1, away_goals=0).has_content(NOW) is True


def test_stale_result_drops_the_app_from_the_cycle():
    app = _app_showing("FT", home_goals=2, away_goals=1)
    assert app.has_content(KICKOFF_UTC + timedelta(hours=47)) is True
    assert app.has_content(KICKOFF_UTC + timedelta(hours=49)) is False


def test_update_uses_next_fixture_endpoint_when_not_live():
    session = FakeSession([_fixture(100, "NS")])
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    app.update(NOW, session)
    assert session.calls == [
        (
            "https://api-football-v1.p.rapidapi.com/v3/fixtures",
            {"team": "1", "next": "1"},
            {"x-rapidapi-key": "key"},
        )
    ]


def test_update_polls_by_fixture_id_once_live():
    session = FakeSession(
        [
            _fixture(100, "NS"),
            _fixture(100, "1H", home_goals=1, away_goals=0),
            _fixture(100, "1H", home_goals=1, away_goals=0),
        ]
    )
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    app.update(NOW, session)  # NS -> queries next-fixture
    app.update(NOW + timedelta(minutes=6), session)  # still queried via next-fixture; status becomes 1H
    app.update(NOW + timedelta(minutes=6, seconds=25), session)  # now live -> queries by fixture id
    assert session.calls[2] == (
        "https://api-football-v1.p.rapidapi.com/v3/fixtures",
        {"id": 100},
        {"x-rapidapi-key": "key"},
    )


def test_second_update_within_fixture_refresh_interval_does_not_refetch():
    session = FakeSession([_fixture(100, "NS")])
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    app.update(NOW, session)
    app.update(NOW + timedelta(minutes=1), session)
    assert len(session.calls) == 1


def test_live_match_refetches_on_much_shorter_interval():
    session = FakeSession(
        [
            _fixture(100, "1H", home_goals=0, away_goals=0),
            _fixture(100, "1H", home_goals=1, away_goals=0),
        ]
    )
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    app.update(NOW, session)
    # Well within the 5-minute fixture interval, but past the 20s live interval.
    app.update(NOW + timedelta(seconds=25), session)
    assert len(session.calls) == 2
    assert app.home_goals == 1


def test_request_failure_keeps_previous_data():
    session = FakeSession([_fixture(100, "NS"), ConnectionError("network down")])
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    app.update(NOW, session)
    app.update(NOW + timedelta(minutes=6), session)
    assert app.status == "NS"


def test_first_request_failure_renders_nothing():
    session = FakeSession([ConnectionError("network down")])
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    app.update(NOW, session)
    assert app.render(NOW) == EMPTY_FRAME
