from matrix_apps.core.status import status_color


def test_good_is_bright_green():
    assert status_color("GOOD") == "#3cff5a"


def test_minor_is_muted_green():
    assert status_color("MINOR") == "#8fd98f"


def test_severe_is_white():
    assert status_color("SEVERE") == "#ffffff"
