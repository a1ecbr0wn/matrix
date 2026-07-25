from datetime import datetime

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
