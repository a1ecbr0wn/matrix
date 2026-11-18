import time
from datetime import datetime, timedelta, timezone

import pytest

from matrix_apps.core import clock
from matrix_apps.core.clock import ZONES, check_timezone, now_utc, to_local


def _utc(*fields):
    return datetime(*fields, tzinfo=timezone.utc)


def _local_wall_clock(utc_instant, tz_name):
    local = to_local(utc_instant, tz_name)
    return (local.year, local.month, local.day, local.hour, local.minute)


def test_now_utc_is_aware_utc_and_close_to_the_system_clock():
    before = int(time.time())
    now = now_utc()
    assert now.tzinfo is not None
    assert now.utcoffset() == timedelta(0)
    assert before <= now.timestamp() <= before + 2


def test_now_utc_reads_the_clock_seconds(monkeypatch):
    monkeypatch.setattr(clock.time, "time", lambda: 1719835200.7)
    assert now_utc() == _utc(2024, 7, 1, 12, 0, 0)


# (UTC instant, zone, expected local year, month, day, hour, minute): either side of every change.
TRANSITIONS = [
    # Europe/London: 01:00 UTC, last Sunday of March and October.
    ((2024, 3, 31, 0, 59), "Europe/London", (2024, 3, 31, 0, 59)),
    ((2024, 3, 31, 1, 0), "Europe/London", (2024, 3, 31, 2, 0)),
    ((2024, 10, 27, 0, 59), "Europe/London", (2024, 10, 27, 1, 59)),
    ((2024, 10, 27, 1, 0), "Europe/London", (2024, 10, 27, 1, 0)),
    # Europe/Paris: the same instants, one hour further east.
    ((2024, 3, 31, 0, 59), "Europe/Paris", (2024, 3, 31, 1, 59)),
    ((2024, 3, 31, 1, 0), "Europe/Paris", (2024, 3, 31, 3, 0)),
    ((2024, 10, 27, 0, 59), "Europe/Paris", (2024, 10, 27, 2, 59)),
    ((2024, 10, 27, 1, 0), "Europe/Paris", (2024, 10, 27, 2, 0)),
    # America/New_York: 02:00 local on the second Sunday of March (07:00 UTC), first Sunday of November (06:00 UTC).
    ((2024, 3, 10, 6, 59), "America/New_York", (2024, 3, 10, 1, 59)),
    ((2024, 3, 10, 7, 0), "America/New_York", (2024, 3, 10, 3, 0)),
    ((2024, 11, 3, 5, 59), "America/New_York", (2024, 11, 3, 1, 59)),
    ((2024, 11, 3, 6, 0), "America/New_York", (2024, 11, 3, 1, 0)),
    # America/Los_Angeles: 10:00 UTC in March, 09:00 UTC in November.
    ((2024, 3, 10, 9, 59), "America/Los_Angeles", (2024, 3, 10, 1, 59)),
    ((2024, 3, 10, 10, 0), "America/Los_Angeles", (2024, 3, 10, 3, 0)),
    ((2024, 11, 3, 8, 59), "America/Los_Angeles", (2024, 11, 3, 1, 59)),
    ((2024, 11, 3, 9, 0), "America/Los_Angeles", (2024, 11, 3, 1, 0)),
    # Australia/Sydney: daylight saving ends 16:00 UTC the Saturday before the first Sunday of April, starts 16:00 UTC
    # the Saturday before the first Sunday of October.
    ((2024, 4, 6, 15, 59), "Australia/Sydney", (2024, 4, 7, 2, 59)),
    ((2024, 4, 6, 16, 0), "Australia/Sydney", (2024, 4, 7, 2, 0)),
    ((2024, 10, 5, 15, 59), "Australia/Sydney", (2024, 10, 6, 1, 59)),
    ((2024, 10, 5, 16, 0), "Australia/Sydney", (2024, 10, 6, 3, 0)),
    # Other years, and the year boundary in the southern hemisphere: Sydney is on daylight time over New Year.
    ((2025, 3, 30, 1, 0), "Europe/London", (2025, 3, 30, 2, 0)),
    ((2026, 10, 25, 0, 59), "Europe/London", (2026, 10, 25, 1, 59)),
    ((2025, 3, 9, 7, 0), "America/New_York", (2025, 3, 9, 3, 0)),
    ((2026, 11, 1, 6, 0), "America/New_York", (2026, 11, 1, 1, 0)),
    ((2024, 12, 31, 14, 0), "Australia/Sydney", (2025, 1, 1, 1, 0)),
    ((2025, 4, 5, 16, 0), "Australia/Sydney", (2025, 4, 6, 2, 0)),
    # Fixed offsets never change.
    ((2024, 3, 31, 1, 0), "Asia/Tokyo", (2024, 3, 31, 10, 0)),
    ((2024, 7, 1, 12, 0), "Asia/Kolkata", (2024, 7, 1, 17, 30)),
    ((2024, 7, 1, 12, 0), "UTC", (2024, 7, 1, 12, 0)),
]


@pytest.mark.parametrize("utc_fields, tz_name, expected", TRANSITIONS)
def test_to_local_changes_offset_exactly_at_each_daylight_saving_change(utc_fields, tz_name, expected):
    assert _local_wall_clock(_utc(*utc_fields), tz_name) == expected


def test_to_local_crosses_midnight_into_the_next_day_and_year():
    assert _local_wall_clock(_utc(2024, 12, 31, 20, 0), "Asia/Tokyo") == (2025, 1, 1, 5, 0)


def test_to_local_result_is_aware_with_the_zones_offset_and_abbreviation():
    summer = to_local(_utc(2024, 7, 1, 12, 0), "Europe/London")
    assert summer.utcoffset() == timedelta(hours=1)
    assert summer.tzinfo.tzname(summer) == "BST"
    winter = to_local(_utc(2024, 1, 1, 12, 0), "Europe/London")
    assert winter.tzinfo.tzname(winter) == "GMT"


def test_to_local_converts_an_aware_datetime_in_any_timezone():
    plus_five = timezone(timedelta(hours=5))
    assert _local_wall_clock(datetime(2024, 7, 1, 17, 0, tzinfo=plus_five), "UTC") == (2024, 7, 1, 12, 0)
    assert _local_wall_clock(datetime(2024, 7, 1, 17, 0, tzinfo=plus_five), "Europe/London") == (2024, 7, 1, 13, 0)


def test_to_local_rejects_a_naive_datetime():
    with pytest.raises(ValueError, match="aware"):
        to_local(datetime(2024, 7, 1, 12, 0), "Europe/London")


def test_to_local_keeps_the_instant():
    instant = _utc(2024, 7, 1, 12, 0)
    assert to_local(instant, "America/New_York") == instant


def test_to_local_accepts_the_example_config_timezones():
    summer_noon = _utc(2024, 7, 1, 12, 0)
    assert to_local(summer_noon, "Europe/London").hour == 13
    assert to_local(summer_noon, "America/New_York").hour == 8


def test_check_timezone_accepts_every_table_entry():
    for name in ZONES:
        assert check_timezone(name) == name


def test_check_timezone_rejects_an_unknown_name_naming_it():
    with pytest.raises(ValueError, match="Mars/Olympus"):
        check_timezone("Mars/Olympus")


def test_to_local_rejects_an_unknown_name():
    with pytest.raises(ValueError, match="Mars/Olympus"):
        to_local(_utc(2024, 7, 1, 12, 0), "Mars/Olympus")


def test_table_matches_zoneinfo_every_hour_for_several_years(stdlib_datetime):
    from zoneinfo import ZoneInfo

    for name in ZONES:
        zone = ZoneInfo(name)
        for year in (2023, 2024, 2025, 2026):
            instant = _utc(year, 1, 1)
            end = _utc(year + 1, 1, 1)
            while instant < end:
                expected = instant.astimezone(zone).utcoffset()
                assert to_local(instant, name).utcoffset() == expected, (name, instant)
                instant += timedelta(hours=1)


def _count_conversions(monkeypatch):
    calls = []
    real = clock._is_dst
    monkeypatch.setattr(clock, "_is_dst", lambda utc, tz_name: calls.append(utc) or real(utc, tz_name))
    return calls


def test_repeated_conversions_of_the_same_instant_are_worked_out_once(monkeypatch):
    calls = _count_conversions(monkeypatch)
    moment = datetime(2031, 4, 9, 12, 0, 5, tzinfo=timezone.utc)
    first = to_local(moment, "Europe/London")
    assert to_local(moment, "Europe/London") == first
    assert to_local(datetime(2031, 4, 9, 12, 0, 5, tzinfo=timezone.utc), "Europe/London") == first
    assert len(calls) == 1


def test_a_different_instant_or_zone_is_worked_out_again(monkeypatch):
    calls = _count_conversions(monkeypatch)
    moment = datetime(2032, 4, 9, 12, 0, 5, tzinfo=timezone.utc)
    to_local(moment, "Europe/London")
    to_local(moment + timedelta(seconds=1), "Europe/London")
    to_local(moment, "America/New_York")
    assert len(calls) == 3


def test_the_same_instant_in_another_utc_offset_converts_correctly_from_the_cache(monkeypatch):
    moment = datetime(2033, 7, 1, 12, 0, 0, tzinfo=timezone.utc)
    in_paris = moment.astimezone(timezone(timedelta(hours=2)))
    assert to_local(moment, "UTC") == moment
    # Same wall-clock fields, a different instant: must not be served the other's result.
    assert to_local(in_paris.replace(tzinfo=timezone.utc), "UTC") == in_paris.replace(tzinfo=timezone.utc)
    assert to_local(in_paris, "UTC") == moment


def test_the_cache_stays_small(monkeypatch):
    start = datetime(2034, 1, 1, tzinfo=timezone.utc)
    for second in range(200):
        to_local(start + timedelta(seconds=second), "UTC")
    assert len(clock._LOCAL_CACHE) <= clock.LOCAL_CACHE_SIZE


def test_a_naive_datetime_is_still_rejected_after_a_cached_conversion():
    moment = datetime(2035, 1, 1, 12, 0, tzinfo=timezone.utc)
    to_local(moment, "UTC")
    with pytest.raises(ValueError):
        to_local(moment.replace(tzinfo=None), "UTC")
