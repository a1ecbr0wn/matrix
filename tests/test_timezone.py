from datetime import datetime, timezone as dt_timezone

from matrix_apps.core.timezone import to_local


def test_to_local_applies_dst_offset_in_summer():
    # 2024-07-01 12:00 UTC -> New York is UTC-4 during DST (EDT)
    dt_utc = datetime(2024, 7, 1, 12, 0, tzinfo=dt_timezone.utc)
    local = to_local(dt_utc, "America/New_York")
    assert local.hour == 8


def test_to_local_applies_standard_offset_in_winter():
    # 2024-01-01 12:00 UTC -> New York is UTC-5 outside DST (EST)
    dt_utc = datetime(2024, 1, 1, 12, 0, tzinfo=dt_timezone.utc)
    local = to_local(dt_utc, "America/New_York")
    assert local.hour == 7
