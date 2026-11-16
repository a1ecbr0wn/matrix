from datetime import datetime, timedelta, timezone as dt_timezone

from matrix_apps.apps.football import FootballApp
from matrix_apps.core.draw_commands import EMPTY_FRAME, Icon, Text

NOW = datetime(2024, 1, 1, 9, 0, 0, tzinfo=dt_timezone.utc)  # a Monday
KICKOFF = "2024-01-06T15:00:00+00:00"  # the Saturday five days later
KICKOFF_UTC = datetime(2024, 1, 6, 15, 0, 0, tzinfo=dt_timezone.utc)

FOOTBALL_ICON = Icon(x=11, y=3, name="football", color="#3cff5a")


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
    def get(self, url, headers=None):
        self.calls.append((url, headers))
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
    app.update(NOW + timedelta(minutes=61), session)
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
            "https://v3.football.api-sports.io/fixtures?team=1&next=1",
            {"x-apisports-key": "key"},
        )
    ]


def test_update_polls_by_fixture_id_once_live():
    start = KICKOFF_UTC - timedelta(minutes=30)
    session = FakeSession(
        [
            _fixture(100, "NS"),
            _fixture(100, "1H", home_goals=1, away_goals=0),
            _fixture(100, "1H", home_goals=1, away_goals=0),
        ]
    )
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    app.update(start, session)  # kickoff ahead -> next-fixture query
    app.update(start + timedelta(minutes=30), session)  # kickoff reached -> by id; status becomes 1H
    app.update(start + timedelta(minutes=32), session)  # live -> still by id
    assert session.calls[0][0].endswith("/fixtures?team=1&next=1")
    assert session.calls[1] == (
        "https://v3.football.api-sports.io/fixtures?id=100",
        {"x-apisports-key": "key"},
    )
    assert session.calls[2][0].endswith("/fixtures?id=100")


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
    in_play = KICKOFF_UTC + timedelta(minutes=30)
    app.update(in_play, session)
    # Well within the hourly fixture interval, but past the 2-minute live interval.
    app.update(in_play + timedelta(minutes=2), session)
    assert len(session.calls) == 2
    assert app.home_goals == 1


def test_request_failure_keeps_previous_data():
    session = FakeSession([_fixture(100, "NS"), ConnectionError("network down")])
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    app.update(NOW, session)
    app.update(NOW + timedelta(minutes=61), session)
    assert app.status == "NS"


def test_first_request_failure_renders_nothing():
    session = FakeSession([ConnectionError("network down")])
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    app.update(NOW, session)
    assert app.render(NOW) == EMPTY_FRAME


def _count_fetches(app, session, start, offsets):
    """Update the app at each offset from start; return the offsets that hit the API."""
    fetched = []
    for offset in offsets:
        before = len(session.calls)
        app.update(start + offset, session)
        if len(session.calls) > before:
            fetched.append(offset)
    return fetched


def test_idle_fixture_is_polled_hourly():
    session = FakeSession([_fixture(100, "NS")] * 3)
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    fetched = _count_fetches(
        app, session, NOW, [timedelta(0), timedelta(minutes=59), timedelta(minutes=60), timedelta(minutes=119)]
    )
    assert fetched == [timedelta(0), timedelta(minutes=60)]


def test_live_match_is_polled_every_two_minutes():
    session = FakeSession([_fixture(100, "1H", home_goals=0, away_goals=0)] * 3)
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    start = KICKOFF_UTC + timedelta(minutes=30)
    fetched = _count_fetches(app, session, start, [timedelta(0), timedelta(minutes=1), timedelta(minutes=2)])
    assert fetched == [timedelta(0), timedelta(minutes=2)]


def test_live_status_before_kickoff_is_not_polled_fast():
    session = FakeSession([_fixture(100, "1H", home_goals=0, away_goals=0)] * 3)
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    start = KICKOFF_UTC - timedelta(hours=1)
    fetched = _count_fetches(app, session, start, [timedelta(0), timedelta(minutes=2)])
    assert fetched == [timedelta(0)]


def test_after_kickoff_an_unstarted_status_is_polled_every_two_minutes():
    start = KICKOFF_UTC - timedelta(minutes=30)
    session = FakeSession([_fixture(100, "NS")] * 4)
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    offsets = [timedelta(0), timedelta(minutes=30), timedelta(minutes=31), timedelta(minutes=32)]
    fetched = _count_fetches(app, session, start, offsets)
    assert fetched == [timedelta(0), timedelta(minutes=30), timedelta(minutes=32)]


def test_stale_unstarted_status_long_after_kickoff_goes_back_to_hourly():
    start = KICKOFF_UTC + timedelta(hours=4)
    session = FakeSession([_fixture(100, "NS")] * 3)
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    fetched = _count_fetches(app, session, start, [timedelta(0), timedelta(minutes=2), timedelta(minutes=60)])
    assert fetched == [timedelta(0), timedelta(minutes=60)]
    assert session.calls[1][0].endswith("/fixtures?team=1&next=1")


def test_postponed_match_after_kickoff_is_polled_hourly():
    start = KICKOFF_UTC + timedelta(minutes=10)
    session = FakeSession([_fixture(100, "PST")] * 3)
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    fetched = _count_fetches(app, session, start, [timedelta(0), timedelta(minutes=2), timedelta(minutes=60)])
    assert fetched == [timedelta(0), timedelta(minutes=60)]
    assert session.calls[1][0].endswith("/fixtures?team=1&next=1")


def test_finished_match_goes_back_to_hourly_polling():
    session = FakeSession([_fixture(100, "FT", home_goals=2, away_goals=1)] * 3)
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    start = KICKOFF_UTC + timedelta(hours=2)
    fetched = _count_fetches(app, session, start, [timedelta(0), timedelta(minutes=2), timedelta(minutes=60)])
    assert fetched == [timedelta(0), timedelta(minutes=60)]
    assert session.calls[1][0].endswith("/fixtures?team=1&next=1")


def test_fixture_past_kickoff_is_requested_by_id():
    start = KICKOFF_UTC - timedelta(minutes=30)
    session = FakeSession([_fixture(100, "NS"), _fixture(100, "1H", home_goals=0, away_goals=0)])
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    app.update(start, session)  # kickoff still ahead -> next-fixture query
    app.update(start + timedelta(minutes=30), session)  # kickoff reached, status still NS -> by id
    assert session.calls[0][0].endswith("/fixtures?team=1&next=1")
    assert session.calls[1][0].endswith("/fixtures?id=100")


def test_request_is_due_as_soon_as_kickoff_has_passed_since_the_last_request():
    start = KICKOFF_UTC - timedelta(minutes=1)
    session = FakeSession([_fixture(100, "NS")] * 3)
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    fetched = _count_fetches(app, session, start, [timedelta(0), timedelta(seconds=30), timedelta(minutes=1)])
    assert fetched == [timedelta(0), timedelta(minutes=1)]


def test_unstarted_status_is_polled_fast_only_within_thirty_minutes_of_kickoff():
    session = FakeSession([_fixture(100, "NS")] * 4)
    inside = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    start = KICKOFF_UTC + timedelta(minutes=20)
    assert _count_fetches(inside, session, start, [timedelta(0), timedelta(minutes=2)]) == [
        timedelta(0),
        timedelta(minutes=2),
    ]
    outside = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    start = KICKOFF_UTC + timedelta(minutes=31)
    assert _count_fetches(outside, session, start, [timedelta(0), timedelta(minutes=2)]) == [timedelta(0)]


def test_live_status_is_polled_fast_only_within_the_match_duration():
    session = FakeSession([_fixture(100, "1H", home_goals=0, away_goals=0)] * 4)
    inside = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    start = KICKOFF_UTC + timedelta(hours=2)
    assert _count_fetches(inside, session, start, [timedelta(0), timedelta(minutes=2)]) == [
        timedelta(0),
        timedelta(minutes=2),
    ]
    stuck = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    start = KICKOFF_UTC + timedelta(hours=3, minutes=30)
    assert _count_fetches(stuck, session, start, [timedelta(0), timedelta(minutes=2)]) == [timedelta(0)]


def test_api_error_response_keeps_the_previous_fixture():
    quota_error = {"response": [], "errors": {"requests": "You have reached the request limit for the day"}}
    session = FakeSession([_fixture(100, "NS"), quota_error])
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    app.update(NOW, session)
    app.update(NOW + timedelta(hours=1), session)
    assert app.match == "AFC WIMBLEDON VS BRISTOL ROVERS"
    assert app.no_fixtures is False
    assert app.has_content(NOW) is True


def test_empty_errors_list_is_not_an_error():
    session = FakeSession([{"response": [], "errors": []}])
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    app.update(NOW, session)
    assert app.no_fixtures is True


def test_clock_moving_backwards_makes_a_request_due():
    session = FakeSession([_fixture(100, "NS")] * 2)
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    fetched = _count_fetches(app, session, NOW, [timedelta(0), timedelta(minutes=-10)])
    assert fetched == [timedelta(0), timedelta(minutes=-10)]


def test_by_id_response_with_no_fixture_forgets_it_and_returns_to_the_next_fixture_query():
    start = KICKOFF_UTC + timedelta(minutes=10)
    session = FakeSession([_fixture(100, "1H", home_goals=0, away_goals=0), {"response": []}, _fixture(101, "NS")])
    app = FootballApp("key", "1", "AFCW", "AFC Wimbledon")
    app.update(start, session)
    app.update(start + timedelta(minutes=2), session)
    app.update(start + timedelta(minutes=62), session)
    urls = [url for url, _ in session.calls]
    assert [u.split("/fixtures")[1] for u in urls] == ["?team=1&next=1", "?id=100", "?team=1&next=1"]
    assert app.fixture_id == 101
