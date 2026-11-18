from datetime import datetime, timezone

import pytest

from matrix_apps.core.schedule import (
    check_night,
    is_app_active,
    is_display_off,
    is_night,
)


# 2024-01-01 is a known Monday; use it as a fixed reference to avoid relying on weekday math.
def test_always_active_when_unset():
    now = datetime(2024, 1, 5, 3, 0)  # Friday
    assert is_app_active(now) is True


def test_active_days_filters_by_weekday():
    friday = datetime(2024, 1, 5, 12, 0)
    saturday = datetime(2024, 1, 6, 12, 0)
    assert is_app_active(friday, active_days="MON,TUE,WED,THU,FRI") is True
    assert is_app_active(saturday, active_days="MON,TUE,WED,THU,FRI") is False


def test_active_hours_simple_window():
    now = datetime(2024, 1, 1, 10, 0)
    assert is_app_active(now, active_start_hour=7, active_end_hour=19) is True
    assert is_app_active(now, active_start_hour=20, active_end_hour=23) is False


def test_active_hours_overnight_wrap():
    late_night = datetime(2024, 1, 1, 23, 30)
    early_morning = datetime(2024, 1, 1, 3, 0)
    midday = datetime(2024, 1, 1, 12, 0)
    assert is_app_active(late_night, active_start_hour=22, active_end_hour=6) is True
    assert is_app_active(early_morning, active_start_hour=22, active_end_hour=6) is True
    assert is_app_active(midday, active_start_hour=22, active_end_hour=6) is False


def test_display_off_unset_never_off():
    now = datetime(2024, 1, 1, 2, 0)
    assert is_display_off(now) is False


def test_display_off_overnight_window():
    late_night = datetime(2024, 1, 1, 23, 30)
    early_morning = datetime(2024, 1, 1, 5, 0)
    midday = datetime(2024, 1, 1, 12, 0)
    assert is_display_off(late_night, off_start_hour=23, off_end_hour=6) is True
    assert is_display_off(early_morning, off_start_hour=23, off_end_hour=6) is True
    assert is_display_off(midday, off_start_hour=23, off_end_hour=6) is False


def _utc(*fields):
    return datetime(*fields, tzinfo=timezone.utc)


def test_app_hours_are_read_in_the_display_timezone_through_daylight_saving():
    # 08:30 UTC is 09:30 in London in July (BST) but 08:30 in January (GMT).
    summer, winter = _utc(2024, 7, 1, 8, 30), _utc(2024, 1, 1, 8, 30)
    window = {"active_start_hour": 9, "active_end_hour": 17}
    assert is_app_active(summer, tz_name="Europe/London", **window) is True
    assert is_app_active(winter, tz_name="Europe/London", **window) is False
    assert is_app_active(summer, **window) is False  # no timezone: the hours are read on `now` as given


def test_app_days_are_read_in_the_display_timezone():
    # 23:30 UTC on Monday is already Tuesday in London in July, and Tuesday morning in Tokyo.
    monday_late = _utc(2024, 7, 1, 23, 30)
    assert is_app_active(monday_late, active_days="TUE", tz_name="Europe/London") is True
    assert is_app_active(monday_late, active_days="MON", tz_name="Europe/London") is False
    assert is_app_active(monday_late, active_days="MON") is True


def test_display_shutdown_hours_are_read_in_the_display_timezone():
    # Off from 23:00 to 06:00: 22:30 UTC is 23:30 in London in July (off), 22:30 in January (on).
    assert is_display_off(_utc(2024, 7, 1, 22, 30), 23, 6, "Europe/London") is True
    assert is_display_off(_utc(2024, 1, 1, 22, 30), 23, 6, "Europe/London") is False
    assert is_display_off(_utc(2024, 7, 1, 22, 30), 23, 6) is False


NIGHT = {"start": "22:30", "end": "07:00", "brightness": 0.2}


def test_no_night_entry_means_no_night_mode():
    assert check_night(None) is None


def test_a_night_entry_becomes_minutes_and_a_brightness():
    assert check_night(NIGHT) == (22 * 60 + 30, 7 * 60, 0.2)


@pytest.mark.parametrize(
    "night",
    [
        "22:30",
        [],
        {"start": "22:30", "end": "07:00"},
        {"start": "22:30", "brightness": 0.2},
        {"end": "07:00", "brightness": 0.2},
        {"start": "2230", "end": "07:00", "brightness": 0.2},
        {"start": "24:00", "end": "07:00", "brightness": 0.2},
        {"start": "22:60", "end": "07:00", "brightness": 0.2},
        {"start": "22:30", "end": "7", "brightness": 0.2},
        {"start": "ab:cd", "end": "07:00", "brightness": 0.2},
        {"start": 22, "end": "07:00", "brightness": 0.2},
        {"start": "22:30", "end": "07:00", "brightness": 1.5},
        {"start": "22:30", "end": "07:00", "brightness": "dim"},
    ],
)
def test_a_bad_night_entry_is_an_error_naming_the_setting(night):
    with pytest.raises(ValueError, match="display.night"):
        check_night(night)


def _night(hour, minute):
    return is_night(datetime(2024, 1, 1, hour, minute), check_night(NIGHT))


def test_the_window_wraps_past_midnight():
    assert _night(23, 0) is True
    assert _night(3, 0) is True
    assert _night(12, 0) is False


def test_the_start_is_included_and_the_end_is_not():
    assert _night(22, 29) is False
    assert _night(22, 30) is True
    assert _night(6, 59) is True
    assert _night(7, 0) is False


def test_a_window_inside_one_day_does_not_wrap():
    window = check_night({"start": "13:00", "end": "14:30", "brightness": 0.1})
    assert is_night(datetime(2024, 1, 1, 13, 0), window) is True
    assert is_night(datetime(2024, 1, 1, 14, 29), window) is True
    assert is_night(datetime(2024, 1, 1, 14, 30), window) is False
    assert is_night(datetime(2024, 1, 1, 23, 0), window) is False


def test_a_start_equal_to_the_end_is_never_night():
    window = check_night({"start": "07:00", "end": "07:00", "brightness": 0.1})
    assert all(is_night(datetime(2024, 1, 1, hour, 0), window) is False for hour in range(24))


def test_no_window_is_never_night():
    assert is_night(datetime(2024, 1, 1, 3, 0), None) is False


def test_night_is_read_in_the_display_timezone():
    # 22:00 UTC is 23:00 in London in July (night) but 22:00 in January, before the 22:30 start (not night).
    window = check_night(NIGHT)
    assert is_night(_utc(2024, 7, 1, 22, 0), window, "Europe/London") is True  # 23:00 BST
    assert is_night(_utc(2024, 1, 1, 22, 0), window, "Europe/London") is False  # 22:00 GMT
    assert is_night(_utc(2024, 7, 1, 22, 0), window) is False  # read as UTC


def test_a_naive_time_with_a_timezone_is_an_error():
    with pytest.raises(ValueError):
        is_night(datetime(2024, 1, 1, 23, 0), check_night(NIGHT), "Europe/London")
