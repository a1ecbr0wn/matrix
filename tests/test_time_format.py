from datetime import datetime

from matrix_apps.core.time_format import colon_visible, format_hh_mm, weekday_abbreviation


def test_format_hh_mm_pads_zeros():
    dt = datetime(2024, 1, 1, 9, 5)
    assert format_hh_mm(dt, colon_visible=True) == "09:05"


def test_format_hh_mm_colon_hidden():
    dt = datetime(2024, 1, 1, 9, 5)
    assert format_hh_mm(dt, colon_visible=False) == "09 05"


def test_format_hh_mm_midnight_rollover():
    dt = datetime(2024, 1, 1, 0, 0)
    assert format_hh_mm(dt, colon_visible=True) == "00:00"


def test_weekday_abbreviation():
    monday = datetime(2024, 1, 1)
    assert weekday_abbreviation(monday) == "MON"


def test_colon_visible_blinks_once_per_second():
    assert colon_visible(0) is True
    assert colon_visible(1) is False
    assert colon_visible(2) is True
