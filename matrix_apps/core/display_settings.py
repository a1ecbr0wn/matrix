"""The display settings as the console lines logged at start-up."""


def _time(minutes):
    return "%02d:%02d" % (minutes // 60, minutes % 60)


def settings_lines(color_mode, brightness, off_start_hour, off_end_hour, night):
    """Return the two console lines that describe the display: its settings, then night mode.

    night is None or the (start_minutes, end_minutes, brightness) tuple from core.schedule.check_night.
    The off window is shown only when both hours are set, as the renderer only uses it then.
    """
    if off_start_hour is None or off_end_hour is None:
        off = "none"
    else:
        off = "%02d:00-%02d:00" % (off_start_hour, off_end_hour)
    lines = ["display: brightness %.2f, color_mode %s, off %s" % (brightness, color_mode, off)]
    if night is None:
        lines.append("night: off")
    else:
        lines.append("night: %s-%s at brightness %.2f" % (_time(night[0]), _time(night[1]), night[2]))
    return lines
