from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

import pytest

from matrix_apps.apps.football import FootballApp
from matrix_apps.core.draw_commands import EMPTY_FRAME, Icon, Text

NOW = datetime(2024, 1, 1, 9, 0, 0, tzinfo=dt_timezone.utc)  # a Monday
KICKOFF = "2024-01-06T15:00:00"  # the Saturday five days later; TheSportsDB timestamps are UTC with no offset
KICKOFF_UTC = datetime(2024, 1, 6, 15, 0, 0, tzinfo=dt_timezone.utc)

FOOTBALL_ICON = Icon(x=11, y=3, name="football", color="#3cff5a")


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
    # TheSportsDB's free key is in the path, so the app sends no headers.
    def get(self, url):
        self.calls.append(url)
        response = self._responses.pop(0)
        if isinstance(response, Exception):
            raise response
        if isinstance(response, int):  # an HTTP status, with no body
            return FakeResponse(None, status_code=response)
        return FakeResponse(response)


def _fixture(
    fixture_id,
    status,
    home_name="AFC Wimbledon",
    away_name="Bristol Rovers",
    home_goals=None,
    away_goals=None,
    date=KICKOFF,
):
    """A TheSportsDB event list with one event. Scores are strings, or None before kickoff."""
    return {
        "events": [
            {
                "idEvent": str(fixture_id),
                "strTimestamp": date,
                "strHomeTeam": home_name,
                "strAwayTeam": away_name,
                "strStatus": status,
                "intHomeScore": None if home_goals is None else str(home_goals),
                "intAwayScore": None if away_goals is None else str(away_goals),
            }
        ]
    }


def _app_showing(status, local_tz=None, **kwargs):
    session = FakeSession([_fixture(100, status, **kwargs)])
    app = FootballApp("1", "AFCW", "AFC Wimbledon", local_tz=local_tz)
    app.update(NOW, session)
    return app


def test_app_is_hidden_before_first_update():
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
    assert app.has_content(NOW) is False
    assert app.render(NOW) == EMPTY_FRAME


def test_update_with_no_session_leaves_app_hidden():
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
    app.update(NOW, session=None)
    assert app.has_content(NOW) is False


def test_match_row_names_both_teams():
    app = _app_showing("NS")
    assert app.match == "AFC WIMBLEDON VS BRISTOL ROVERS"
    match_row = app.render(NOW).rows[0]
    assert match_row.text == "AFC WIMBLEDON VS BRISTOL ROVERS"
    assert match_row.size == "small"
    assert match_row.y == 16
    # 31 chars * 4px = 124px, wider than the 64px strip — starts at the left edge, then scrolls.
    assert match_row.x == 0


def test_upcoming_fixture_shows_weekday_and_kickoff_time():
    app = _app_showing("NS")
    assert app.render(NOW).rows[1] == Text(x=5, y=24, text="SAT 15:00", color="#3cff5a", size="large")


def test_distant_fixture_shows_calendar_date_instead_of_weekday():
    app = _app_showing("NS", date="2024-01-20T15:00:00")
    assert app.render(NOW).rows[1].text == "20/01 15:00"


def test_a_timestamp_with_no_offset_is_utc():
    app = _app_showing("NS", date="2024-01-06T18:45:00")
    assert app.kickoff_utc == datetime(2024, 1, 6, 18, 45, tzinfo=dt_timezone.utc)
    assert app.render(NOW).rows[1].text == "SAT 18:45"


def test_kickoff_is_shown_in_the_displays_timezone():
    # 18:45 UTC in January is 13:45 in New York (EST, UTC-5).
    app = _app_showing("NS", local_tz="America/New_York", date="2024-01-06T18:45:00")
    assert app.render(NOW).rows[1].text == "SAT 13:45"


def test_kickoff_timezone_can_shift_the_weekday():
    # 00:30 UTC Sunday is still Saturday evening in New York.
    app = _app_showing("NS", local_tz="America/New_York", date="2024-01-07T00:30:00")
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
    session = FakeSession([{"events": None}])
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
    app.update(NOW, session)
    assert app.no_fixtures is True
    assert app.has_content(NOW) is False


def test_no_upcoming_fixture_forgets_the_previous_one():
    session = FakeSession([_fixture(100, "FT", home_goals=2, away_goals=1), {"events": None}])
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
    app.update(NOW, session)
    app.update(NOW + timedelta(minutes=61), session)
    assert app.match is None
    assert app.status is None


def test_failing_fetch_leaves_the_app_hidden():
    session = FakeSession([ConnectionError("network down")])
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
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
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
    app.update(NOW, session)
    assert session.calls == ["https://www.thesportsdb.com/api/v1/json/123/eventsnext.php?id=1"]


def test_update_polls_by_fixture_id_once_live():
    start = KICKOFF_UTC - timedelta(minutes=30)
    session = FakeSession(
        [
            _fixture(100, "NS"),
            _fixture(100, "1H", home_goals=1, away_goals=0),
            _fixture(100, "1H", home_goals=1, away_goals=0),
        ]
    )
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
    app.update(start, session)  # kickoff ahead -> next-fixture query
    app.update(start + timedelta(minutes=30), session)  # kickoff reached -> by id; status becomes 1H
    app.update(start + timedelta(minutes=32), session)  # live -> still by id
    assert session.calls[0].endswith("/eventsnext.php?id=1")
    assert session.calls[1] == "https://www.thesportsdb.com/api/v1/json/123/lookupevent.php?id=100"
    assert session.calls[2].endswith("/lookupevent.php?id=100")


def test_second_update_within_fixture_refresh_interval_does_not_refetch():
    session = FakeSession([_fixture(100, "NS")])
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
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
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
    in_play = KICKOFF_UTC + timedelta(minutes=30)
    app.update(in_play, session)
    # Well within the hourly fixture interval, but past the 2-minute live interval.
    app.update(in_play + timedelta(minutes=2), session)
    assert len(session.calls) == 2
    assert app.home_goals == 1


def test_request_failure_keeps_previous_data():
    session = FakeSession([_fixture(100, "NS"), ConnectionError("network down")])
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
    app.update(NOW, session)
    app.update(NOW + timedelta(minutes=61), session)
    assert app.status == "NS"


def test_first_request_failure_renders_nothing():
    session = FakeSession([ConnectionError("network down")])
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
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
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
    fetched = _count_fetches(
        app, session, NOW, [timedelta(0), timedelta(minutes=59), timedelta(minutes=60), timedelta(minutes=119)]
    )
    assert fetched == [timedelta(0), timedelta(minutes=60)]


def test_live_match_is_polled_every_two_minutes():
    session = FakeSession([_fixture(100, "1H", home_goals=0, away_goals=0)] * 3)
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
    start = KICKOFF_UTC + timedelta(minutes=30)
    fetched = _count_fetches(app, session, start, [timedelta(0), timedelta(minutes=1), timedelta(minutes=2)])
    assert fetched == [timedelta(0), timedelta(minutes=2)]


def test_live_status_before_kickoff_is_not_polled_fast():
    session = FakeSession([_fixture(100, "1H", home_goals=0, away_goals=0)] * 3)
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
    start = KICKOFF_UTC - timedelta(hours=1)
    fetched = _count_fetches(app, session, start, [timedelta(0), timedelta(minutes=2)])
    assert fetched == [timedelta(0)]


def test_after_kickoff_an_unstarted_status_is_polled_every_two_minutes():
    start = KICKOFF_UTC - timedelta(minutes=30)
    session = FakeSession([_fixture(100, "NS")] * 4)
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
    offsets = [timedelta(0), timedelta(minutes=30), timedelta(minutes=31), timedelta(minutes=32)]
    fetched = _count_fetches(app, session, start, offsets)
    assert fetched == [timedelta(0), timedelta(minutes=30), timedelta(minutes=32)]


def test_stale_unstarted_status_long_after_kickoff_goes_back_to_hourly():
    start = KICKOFF_UTC + timedelta(hours=4)
    session = FakeSession([_fixture(100, "NS")] * 3)
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
    fetched = _count_fetches(app, session, start, [timedelta(0), timedelta(minutes=2), timedelta(minutes=60)])
    assert fetched == [timedelta(0), timedelta(minutes=60)]
    assert session.calls[1].endswith("/eventsnext.php?id=1")


def test_postponed_match_after_kickoff_is_polled_hourly():
    start = KICKOFF_UTC + timedelta(minutes=10)
    session = FakeSession([_fixture(100, "PST")] * 3)
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
    fetched = _count_fetches(app, session, start, [timedelta(0), timedelta(minutes=2), timedelta(minutes=60)])
    assert fetched == [timedelta(0), timedelta(minutes=60)]
    assert session.calls[1].endswith("/eventsnext.php?id=1")


def test_finished_match_goes_back_to_hourly_polling():
    session = FakeSession([_fixture(100, "FT", home_goals=2, away_goals=1)] * 3)
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
    start = KICKOFF_UTC + timedelta(hours=2)
    fetched = _count_fetches(app, session, start, [timedelta(0), timedelta(minutes=2), timedelta(minutes=60)])
    assert fetched == [timedelta(0), timedelta(minutes=60)]
    assert session.calls[1].endswith("/eventsnext.php?id=1")


def test_fixture_past_kickoff_is_requested_by_id():
    start = KICKOFF_UTC - timedelta(minutes=30)
    session = FakeSession([_fixture(100, "NS"), _fixture(100, "1H", home_goals=0, away_goals=0)])
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
    app.update(start, session)  # kickoff still ahead -> next-fixture query
    app.update(start + timedelta(minutes=30), session)  # kickoff reached, status still NS -> by id
    assert session.calls[0].endswith("/eventsnext.php?id=1")
    assert session.calls[1].endswith("/lookupevent.php?id=100")


def test_request_is_due_as_soon_as_kickoff_has_passed_since_the_last_request():
    start = KICKOFF_UTC - timedelta(minutes=1)
    session = FakeSession([_fixture(100, "NS")] * 3)
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
    fetched = _count_fetches(app, session, start, [timedelta(0), timedelta(seconds=30), timedelta(minutes=1)])
    assert fetched == [timedelta(0), timedelta(minutes=1)]


def test_unstarted_status_is_polled_fast_only_within_thirty_minutes_of_kickoff():
    session = FakeSession([_fixture(100, "NS")] * 4)
    inside = FootballApp("1", "AFCW", "AFC Wimbledon")
    start = KICKOFF_UTC + timedelta(minutes=20)
    assert _count_fetches(inside, session, start, [timedelta(0), timedelta(minutes=2)]) == [
        timedelta(0),
        timedelta(minutes=2),
    ]
    outside = FootballApp("1", "AFCW", "AFC Wimbledon")
    start = KICKOFF_UTC + timedelta(minutes=31)
    assert _count_fetches(outside, session, start, [timedelta(0), timedelta(minutes=2)]) == [timedelta(0)]


def test_live_status_is_polled_fast_only_within_the_match_duration():
    session = FakeSession([_fixture(100, "1H", home_goals=0, away_goals=0)] * 4)
    inside = FootballApp("1", "AFCW", "AFC Wimbledon")
    start = KICKOFF_UTC + timedelta(hours=2)
    assert _count_fetches(inside, session, start, [timedelta(0), timedelta(minutes=2)]) == [
        timedelta(0),
        timedelta(minutes=2),
    ]
    stuck = FootballApp("1", "AFCW", "AFC Wimbledon")
    start = KICKOFF_UTC + timedelta(hours=3, minutes=30)
    assert _count_fetches(stuck, session, start, [timedelta(0), timedelta(minutes=2)]) == [timedelta(0)]


def test_a_non_success_response_keeps_the_previous_fixture():
    session = FakeSession([_fixture(100, "NS"), 429])
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
    app.update(NOW, session)
    app.update(NOW + timedelta(hours=1), session)
    assert app.match == "AFC WIMBLEDON VS BRISTOL ROVERS"
    assert app.no_fixtures is False
    assert app.has_content(NOW) is True


def test_a_non_success_first_response_is_not_taken_for_no_fixture():
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
    app.update(NOW, FakeSession([500]))
    assert app.no_fixtures is False


def test_an_empty_events_list_means_no_fixture():
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
    app.update(NOW, FakeSession([{"events": []}]))
    assert app.no_fixtures is True


def test_scores_arrive_as_strings_and_are_shown_as_numbers():
    app = _app_showing("2H", home_goals=10, away_goals=2)
    assert (app.home_goals, app.away_goals) == (10, 2)
    assert app.render(NOW).rows[1].text == "10-2"


def test_only_the_first_event_is_used():
    second = _fixture(101, "NS", home_name="Other", away_name="Team")["events"][0]
    response = _fixture(100, "NS")
    response["events"].append(second)
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
    app.update(NOW, FakeSession([response]))
    assert app.fixture_id == "100"


def test_clock_moving_backwards_makes_a_request_due():
    session = FakeSession([_fixture(100, "NS")] * 2)
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
    fetched = _count_fetches(app, session, NOW, [timedelta(0), timedelta(minutes=-10)])
    assert fetched == [timedelta(0), timedelta(minutes=-10)]


def test_by_id_response_with_no_fixture_forgets_it_and_returns_to_the_next_fixture_query():
    start = KICKOFF_UTC + timedelta(minutes=10)
    session = FakeSession([_fixture(100, "1H", home_goals=0, away_goals=0), {"events": None}, _fixture(101, "NS")])
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
    app.update(start, session)
    app.update(start + timedelta(minutes=2), session)
    app.update(start + timedelta(minutes=62), session)
    assert [u.split("/json/123/")[1] for u in session.calls] == [
        "eventsnext.php?id=1",
        "lookupevent.php?id=100",
        "eventsnext.php?id=1",
    ]
    assert app.fixture_id == "101"


@pytest.mark.parametrize(
    "field, value",
    [
        ("strTimestamp", None),
        ("strTimestamp", "soon"),
        ("strStatus", None),
        ("idEvent", None),
        ("strHomeTeam", None),
        ("strAwayTeam", None),
        ("intHomeScore", ""),
        ("intHomeScore", "n/a"),
        ("intAwayScore", "x"),
    ],
)
def test_a_malformed_event_is_a_failed_fetch_that_keeps_every_field_of_the_previous_one(field, value):
    bad = _fixture(101, "2H", home_goals=3, away_goals=3, date="2024-01-06T16:00:00")
    bad["events"][0][field] = value
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
    app.update(NOW, FakeSession([_fixture(100, "NS"), bad]))
    app.update(NOW + timedelta(hours=1), FakeSession([bad]))
    assert (app.fixture_id, app.status, app.match) == ("100", "NS", "AFC WIMBLEDON VS BRISTOL ROVERS")
    assert (app.home_goals, app.away_goals, app.kickoff_utc) == (None, None, KICKOFF_UTC)


def test_an_event_missing_a_key_is_a_failed_fetch():
    bad = _fixture(101, "NS")
    del bad["events"][0]["intHomeScore"]
    app = FootballApp("1", "AFCW", "AFC Wimbledon")
    app.update(NOW, FakeSession([_fixture(100, "NS")]))
    app.update(NOW + timedelta(hours=1), FakeSession([bad]))
    assert app.fixture_id == "100"


def test_the_slot_is_held_while_the_long_match_row_has_not_finished_scrolling():
    app = _app_showing("NS")  # "AFC WIMBLEDON VS BRISTOL ROVERS" is wider than the strip
    assert app.scrolling_done() is True  # nothing has been shown yet
    app.render(NOW)
    assert app.scrolling_done() is False


def test_a_short_match_row_never_holds_the_slot():
    app = _app_showing("NS", home_name="AFC", away_name="ABC")
    app.render(NOW)
    assert app.scrolling_done() is True
