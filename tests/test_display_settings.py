from matrix_apps.core.display_settings import settings_lines
from matrix_apps.core.schedule import check_night


def test_the_display_line_gives_brightness_colour_order_and_off_hours():
    lines = settings_lines("BRG", 0.5, 23, 6, None)
    assert lines[0] == "display: brightness 0.50, color_mode BRG, off 23:00-06:00"


def test_no_off_window_is_logged_as_none():
    assert settings_lines("RGB", 1.0, None, None, None)[0] == "display: brightness 1.00, color_mode RGB, off none"
    assert settings_lines("RGB", 1.0, 23, None, None)[0].endswith("off none")


def test_the_night_line_gives_the_window_and_brightness():
    night = check_night({"start": "22:30", "end": "07:00", "brightness": 0.2})
    assert settings_lines("RGB", 1.0, None, None, night)[1] == "night: 22:30-07:00 at brightness 0.20"


def test_no_night_entry_is_logged_as_off():
    assert settings_lines("RGB", 1.0, None, None, None)[1] == "night: off"
