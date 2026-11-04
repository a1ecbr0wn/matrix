from datetime import datetime, timezone

from matrix_apps.core.schedule import is_app_active, is_display_off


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
