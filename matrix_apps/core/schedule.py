DAY_NAMES = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]


def _hour_in_window(hour, start_hour, end_hour):
    if start_hour <= end_hour:
        return start_hour <= hour < end_hour
    return hour >= start_hour or hour < end_hour


def is_app_active(now, active_days=None, active_start_hour=None, active_end_hour=None):
    if active_days:
        days = active_days if isinstance(active_days, (list, tuple)) else active_days.split(",")
        days = [d.strip() for d in days]
        if DAY_NAMES[now.weekday()] not in days:
            return False
    if active_start_hour is not None and active_end_hour is not None:
        if not _hour_in_window(now.hour, active_start_hour, active_end_hour):
            return False
    return True


def is_display_off(now, off_start_hour=None, off_end_hour=None):
    if off_start_hour is None or off_end_hour is None:
        return False
    return _hour_in_window(now.hour, off_start_hour, off_end_hour)
