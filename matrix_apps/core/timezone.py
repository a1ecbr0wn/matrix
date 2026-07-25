try:
    from tzdb import timezone as _tzdb_timezone

    def to_local(dt_utc, tz_name):
        return dt_utc.replace(tzinfo=_tzdb_timezone("UTC")).astimezone(_tzdb_timezone(tz_name))

except ImportError:
    from zoneinfo import ZoneInfo
    from datetime import timezone as _dt_timezone

    def to_local(dt_utc, tz_name):
        return dt_utc.replace(tzinfo=_dt_timezone.utc).astimezone(ZoneInfo(tz_name))
