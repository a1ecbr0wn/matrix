from datetime import datetime
from datetime import timezone as dt_timezone

import pytest

from matrix_apps.apps.countdown import CountdownApp, is_leap_year
from matrix_apps.core.draw_commands import Icon, text_pixel_width
from matrix_apps.core.layout import MATRIX_WIDTH

UTC = dt_timezone.utc
XMAS = {"name": "Christmas Day", "date": "12-25"}


def _at(year, month, day, hour=12, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=UTC)


def _app(events, local_tz="UTC"):
    return CountdownApp(events, local_tz)


def _texts(app, now):
    frame = app.render(now)
    return [row.text for row in frame.rows]


# --- leap years ---


@pytest.mark.parametrize(
    "year,leap",
    [
        (2024, True),
        (2028, True),
        (2027, False),
        (2100, False),
        (2000, True),
        (1900, False),
    ],
)
def test_gregorian_leap_year_rule(year, leap):
    assert is_leap_year(year) is leap


# --- the next event ---


def test_a_yearly_event_later_this_year_counts_the_days_to_it():
    app = _app([XMAS])
    assert app.next_event(_at(2026, 12, 20)) == ("Christmas Day", 5)


def test_a_yearly_event_today_is_zero_days_away():
    assert _app([XMAS]).next_event(_at(2026, 12, 25)) == ("Christmas Day", 0)


def test_a_yearly_event_passed_this_year_counts_to_next_year():
    # 26 Dec 2026 to 25 Dec 2027
    assert _app([XMAS]).next_event(_at(2026, 12, 26)) == ("Christmas Day", 364)


def test_the_count_spans_a_leap_day_in_the_next_year():
    # 26 Dec 2027 to 25 Dec 2028 is 365 days: 2028 is a leap year but 29 Feb 2028 falls inside the span.
    assert _app([XMAS]).next_event(_at(2027, 12, 26)) == ("Christmas Day", 365)


def test_a_one_off_in_the_future_counts_down_to_its_own_date():
    app = _app([{"name": "Summer holiday", "date": "2027-07-10"}])
    assert app.next_event(_at(2027, 7, 5)) == ("Summer holiday", 5)


def test_a_one_off_today_is_zero_days_away():
    app = _app([{"name": "Move", "date": "2027-07-10"}])
    assert app.next_event(_at(2027, 7, 10)) == ("Move", 0)


def test_a_one_off_in_the_past_is_ignored():
    app = _app([{"name": "Move", "date": "2027-07-10"}])
    assert app.next_event(_at(2027, 7, 11)) is None


def test_a_one_off_a_year_ahead_is_counted_in_days():
    app = _app([{"name": "Move", "date": "2028-01-01"}])
    assert app.next_event(_at(2027, 1, 1)) == ("Move", 365)


def test_the_soonest_of_several_events_is_shown():
    app = _app(
        [
            XMAS,
            {"name": "New Year", "date": "01-01"},
            {"name": "Birthday", "date": "03-14"},
        ]
    )
    assert app.next_event(_at(2026, 12, 20)) == ("Christmas Day", 5)
    assert app.next_event(_at(2026, 12, 26)) == ("New Year", 6)
    assert app.next_event(_at(2027, 1, 2)) == ("Birthday", 71)


def test_events_are_found_whatever_order_they_are_listed():
    app = _app(
        [{"name": "Birthday", "date": "03-14"}, {"name": "New Year", "date": "01-01"}]
    )
    assert app.next_event(_at(2026, 12, 30)) == ("New Year", 2)


def test_two_events_on_the_same_day_show_the_one_listed_first():
    app = _app(
        [{"name": "First", "date": "06-01"}, {"name": "Second", "date": "06-01"}]
    )
    assert app.next_event(_at(2026, 5, 30)) == ("First", 2)
    app = _app(
        [{"name": "Second", "date": "06-01"}, {"name": "First", "date": "06-01"}]
    )
    assert app.next_event(_at(2026, 5, 30)) == ("Second", 2)


def test_a_one_off_and_a_yearly_event_on_the_same_day_show_the_one_listed_first_in_either_order():
    app = _app(
        [{"name": "Yearly", "date": "06-01"}, {"name": "Once", "date": "2026-06-01"}]
    )
    assert app.next_event(_at(2026, 5, 30)) == ("Yearly", 2)


def test_a_yearly_and_a_one_off_on_the_same_day_show_the_one_listed_first():
    app = _app(
        [{"name": "Once", "date": "2026-06-01"}, {"name": "Yearly", "date": "06-01"}]
    )
    assert app.next_event(_at(2026, 5, 30)) == ("Once", 2)


def test_the_day_after_a_one_off_the_yearly_event_is_next():
    app = _app([{"name": "Move", "date": "2026-12-24"}, XMAS])
    assert app.next_event(_at(2026, 12, 24)) == ("Move", 0)
    assert app.next_event(_at(2026, 12, 25)) == ("Christmas Day", 0)


def test_no_upcoming_event_gives_none():
    assert (
        _app([{"name": "Move", "date": "2020-01-01"}]).next_event(_at(2026, 1, 1))
        is None
    )


# --- the leap day ---

LEAP = {"name": "Leap day", "date": "02-29"}


def test_a_leap_day_event_counts_down_in_a_leap_year_before_the_day():
    assert _app([LEAP]).next_event(_at(2028, 2, 20)) == ("Leap day", 9)


def test_a_leap_day_event_counts_down_from_earlier_in_a_leap_year():
    assert _app([LEAP]).next_event(_at(2028, 1, 1)) == ("Leap day", 59)


def test_a_leap_day_event_is_today_on_the_day():
    assert _app([LEAP]).next_event(_at(2028, 2, 29)) == ("Leap day", 0)


def test_a_leap_day_event_is_not_shown_once_the_day_has_passed():
    assert _app([LEAP]).next_event(_at(2028, 3, 1)) is None


@pytest.mark.parametrize("year", [2026, 2027, 2029, 2100])
def test_a_leap_day_event_is_not_shown_in_a_year_that_is_not_a_leap_year(year):
    assert _app([LEAP]).next_event(_at(year, 1, 1)) is None
    assert _app([LEAP]).next_event(_at(year, 12, 31)) is None


def test_a_leap_day_event_is_not_shown_late_in_the_year_before_a_leap_year():
    assert _app([LEAP]).next_event(_at(2027, 12, 31)) is None


def test_a_leap_day_event_is_shown_in_the_year_2000_but_not_2100():
    assert _app([LEAP]).next_event(_at(2000, 1, 1)) == ("Leap day", 59)
    assert _app([LEAP]).next_event(_at(2100, 1, 1)) is None


def test_other_events_are_shown_when_the_leap_day_event_is_hidden():
    assert _app([LEAP, XMAS]).next_event(_at(2027, 3, 1)) == ("Christmas Day", 299)


def test_a_leap_day_event_loses_to_a_nearer_event_in_a_leap_year():
    assert _app([LEAP, {"name": "Near", "date": "02-10"}]).next_event(
        _at(2028, 2, 1)
    ) == ("Near", 9)


# --- the local date ---


def test_the_day_is_the_date_on_the_local_clock():
    app = _app([{"name": "Move", "date": "2026-07-02"}], "Europe/London")
    # 23:30 UTC on 1 July is 00:30 BST on 2 July: the day itself.
    assert app.next_event(_at(2026, 7, 1, 23, 30)) == ("Move", 0)
    # 22:30 UTC is 23:30 BST on 1 July: one day to go.
    assert app.next_event(_at(2026, 7, 1, 22, 30)) == ("Move", 1)


def test_the_day_changes_at_local_midnight_not_utc_midnight():
    app = _app([{"name": "Move", "date": "2026-07-02"}], "America/New_York")
    # 03:00 UTC on 2 July is 23:00 EDT on 1 July.
    assert app.next_event(_at(2026, 7, 2, 3, 0)) == ("Move", 1)
    # 04:00 UTC on 2 July is midnight EDT.
    assert app.next_event(_at(2026, 7, 2, 4, 0)) == ("Move", 0)


def test_with_no_local_zone_the_date_is_that_of_the_time_given():
    app = CountdownApp([{"name": "Move", "date": "2026-07-02"}], None)
    assert app.next_event(_at(2026, 7, 1, 23, 30)) == ("Move", 1)


def test_the_count_does_not_depend_on_the_time_of_day():
    app = _app([XMAS])
    assert app.next_event(_at(2026, 12, 20, 0, 0)) == app.next_event(
        _at(2026, 12, 20, 23, 59)
    )


# --- the rows ---


def test_several_days_away_shows_until_the_event_and_the_days():
    assert _texts(_app([XMAS]), _at(2026, 12, 20)) == ["UNTIL CHRISTMAS DAY", "5 DAYS"]


def test_one_day_away_reads_one_day():
    assert _texts(_app([XMAS]), _at(2026, 12, 24)) == ["UNTIL CHRISTMAS DAY", "1 DAY"]


def test_on_the_day_it_says_today_is_the_event():
    assert _texts(_app([XMAS]), _at(2026, 12, 25)) == ["TODAY IS", "CHRISTMAS DAY"]


def test_the_day_after_the_event_counts_down_to_the_next_one():
    app = _app([XMAS, {"name": "New Year", "date": "01-01"}])
    assert _texts(app, _at(2026, 12, 26)) == ["UNTIL NEW YEAR", "6 DAYS"]


def test_text_is_in_capitals():
    app = _app([{"name": "mixed Case name", "date": "2026-12-25"}])
    assert _texts(app, _at(2026, 12, 1)) == ["UNTIL MIXED CASE NAME", "24 DAYS"]


def test_the_first_row_is_small_grey_and_the_second_large_green():
    first, second = _app([XMAS]).render(_at(2026, 12, 20)).rows
    assert (first.size, first.color) == ("small", "#a0a0a0")
    assert (second.size, second.color) == ("large", "#3cff5a")
    assert first.y < second.y


def test_the_icon_is_the_calendar_in_the_apps_tint():
    icon = _app([XMAS]).render(_at(2026, 12, 20)).icon
    assert isinstance(icon, Icon)
    assert (icon.name, icon.color) == ("calendar", "#3cff5a")


def test_christmas_day_is_wider_than_the_strip_and_scrolls():
    assert text_pixel_width("UNTIL CHRISTMAS DAY", "small") > MATRIX_WIDTH
    app = _app([XMAS])
    app.render(_at(2026, 12, 20))
    assert not app.scrolling_done()


def test_a_long_name_scrolls_and_the_rows_are_listed_for_the_cycler():
    app = _app([{"name": "A very long event name indeed", "date": "12-25"}])
    now = _at(2026, 12, 20)
    app.render(now)
    assert len(app.scroll_rows) == 2
    first = app.render(now).rows[0]
    assert first.x == 0  # wider than the strip: starts at the left edge
    assert not app.scrolling_done()


def test_a_short_name_does_not_hold_the_slot():
    app = _app([{"name": "Party", "date": "12-25"}])
    app.render(_at(2026, 12, 20))
    assert app.scrolling_done()


# --- has_content and update ---


def test_has_content_while_an_event_is_upcoming():
    assert _app([XMAS]).has_content(_at(2026, 12, 20)) is True


def test_has_no_content_with_no_upcoming_event():
    app = _app([{"name": "Move", "date": "2020-01-01"}])
    assert app.has_content(_at(2026, 1, 1)) is False


def test_has_no_content_when_only_a_leap_day_event_is_listed_in_an_ordinary_year():
    assert _app([LEAP]).has_content(_at(2027, 1, 1)) is False


def test_the_app_follows_the_clock_across_midnight_without_an_update():
    app = _app([XMAS])
    assert _texts(app, _at(2026, 12, 24, 23, 59)) == ["UNTIL CHRISTMAS DAY", "1 DAY"]
    assert _texts(app, _at(2026, 12, 25, 0, 0)) == ["TODAY IS", "CHRISTMAS DAY"]


def test_update_needs_no_session_and_does_not_fail():
    app = _app([XMAS])
    app.update(_at(2026, 12, 20), None)
    assert app.has_content(_at(2026, 12, 20)) is True


def test_render_with_no_upcoming_event_is_empty():
    app = _app([{"name": "Move", "date": "2020-01-01"}])
    frame = app.render(_at(2026, 1, 1))
    assert frame.rows == []


# --- checking the events ---


@pytest.mark.parametrize(
    "events",
    [
        None,
        [],
        "12-25",
        {"name": "x", "date": "12-25"},
        ["12-25"],
        [{"date": "12-25"}],
        [{"name": "Christmas Day"}],
        [{"name": "", "date": "12-25"}],
        [{"name": "   ", "date": "12-25"}],
        [{"name": 5, "date": "12-25"}],
        [{"name": "x", "date": 1225}],
        [{"name": "x", "date": ""}],
        [{"name": "x", "date": "12/25"}],
        [{"name": "x", "date": "1225"}],
        [{"name": "x", "date": "12-25-2026"}],
        [{"name": "x", "date": "26-12-25"}],
        [{"name": "x", "date": "2026-1-5"}],
        [{"name": "x", "date": "1-5"}],
        [{"name": "x", "date": "ab-cd"}],
        [{"name": "x", "date": "02-30"}],
        [{"name": "x", "date": "13-01"}],
        [{"name": "x", "date": "00-10"}],
        [{"name": "x", "date": "04-31"}],
        [{"name": "x", "date": "2027-13-01"}],
        [{"name": "x", "date": "2027-02-29"}],
        [{"name": "x", "date": "2027-00-10"}],
        [{"name": "x", "date": "0000-01-01"}],
        [XMAS, {"name": "bad", "date": "02-30"}],
    ],
)
def test_an_invalid_events_list_is_an_error_at_construction(events):
    with pytest.raises(ValueError):
        CountdownApp(events, "UTC")


def test_the_error_names_the_bad_event():
    with pytest.raises(ValueError) as caught:
        CountdownApp([XMAS, {"name": "Holiday", "date": "02-30"}], "UTC")
    assert "Holiday" in str(caught.value)
    assert "02-30" in str(caught.value)


def test_the_error_for_a_missing_name_says_which_event():
    with pytest.raises(ValueError) as caught:
        CountdownApp([XMAS, {"date": "03-03"}], "UTC")
    assert "name" in str(caught.value)
    assert "event 2" in str(caught.value)
    assert "name" in str(caught.value)


def test_a_leap_day_event_and_a_valid_one_off_are_accepted():
    CountdownApp([LEAP, {"name": "Once", "date": "2028-02-29"}], "UTC")
