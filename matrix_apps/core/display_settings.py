"""The display settings as the console lines logged at start-up."""


def _time(minutes):
    """Format minutes since midnight as "HH:MM"."""
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def settings_lines(color_mode, brightness, off_start_hour, off_end_hour, night):
    """Return the two console lines that describe the display: its settings, then night mode.

    night is None or the (start_minutes, end_minutes, brightness) tuple from core.schedule.check_night.
    The off window is shown only when both hours are set, as the renderer only uses it then.
    """
    if off_start_hour is None or off_end_hour is None:
        off = "none"
    else:
        off = f"{off_start_hour:02d}:00-{off_end_hour:02d}:00"
    lines = [f"display: brightness {brightness:.2f}, color_mode {color_mode}, off {off}"]
    if night is None:
        lines.append("night: off")
    else:
        lines.append(f"night: {_time(night[0])}-{_time(night[1])} at brightness {night[2]:.2f}")
    return lines
