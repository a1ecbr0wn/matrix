import copy
import json
import os

import pytest

from matrix_apps.core.config_validation import validate_config

EXAMPLE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.json.example")

WEATHER = {"type": "weather", "location": "London,UK"}
STATION = {
    "type": "tube_station",
    "station_id": "940GZZLUSFS",
    "line_id": "district",
    "direction": "eastbound",
    "label": "Southfields",
}


def _config(*apps, **sections):
    config = {"local_clock": {"tz": "Europe/London", "label": "LDN"}, "api_keys": {}, "app": list(apps)}
    config.update(sections)
    return config


def _paths(errors):
    return [path for path, _ in errors]


def _messages(errors):
    return {path: message for path, message in errors}


def test_the_example_configuration_is_valid():
    with open(EXAMPLE) as f:
        assert validate_config(json.load(f)) == []


def test_a_minimal_configuration_with_no_apps_is_valid():
    assert validate_config(_config()) == []


def test_apps_with_and_without_names_are_valid():
    assert validate_config(_config(dict(WEATHER, name="london"), STATION)) == []


def test_validation_does_not_change_the_configuration():
    config = _config(dict(WEATHER, name="london"), STATION, display={"brightness": 0.5})
    before = copy.deepcopy(config)
    validate_config(config)
    assert config == before


def test_a_configuration_that_is_not_an_object_has_one_error_at_the_root():
    assert validate_config([]) == [("", "the configuration must be an object")]


@pytest.mark.parametrize("section", ["local_clock", "display", "api_keys", "control_api", "update"])
def test_a_section_that_is_not_an_object_is_an_error(section):
    errors = validate_config(_config(**{section: []}))
    assert (section, "must be an object") in errors


def test_a_hostname_that_is_not_text_is_an_error():
    assert ("hostname", "must be text") in validate_config(_config(hostname=5))


def test_a_missing_local_clock_is_an_error():
    config = _config()
    del config["local_clock"]
    assert ("local_clock", "is required") in validate_config(config)


def test_a_local_clock_missing_its_label_names_the_key():
    config = _config(local_clock={"tz": "Europe/London"})
    assert ("local_clock.label", "is required") in validate_config(config)


def test_an_unknown_local_clock_timezone_is_reported_with_its_message():
    errors = _messages(validate_config(_config(local_clock={"tz": "Mars/Base", "label": "M"})))
    assert "Unknown timezone 'Mars/Base'" in errors["local_clock.tz"]


@pytest.mark.parametrize(
    ("display", "path"),
    [
        ({"color_mode": "XYZ"}, "display.color_mode"),
        ({"brightness": 2}, "display.brightness"),
        ({"night": {"start": "22:00"}}, "display.night"),
    ],
)
def test_a_bad_display_setting_is_reported_at_its_own_path(display, path):
    assert path in _paths(validate_config(_config(display=display)))


def test_good_display_settings_are_valid():
    display = {"color_mode": "RGB", "brightness": 0.5, "night": {"start": "22:00", "end": "07:00", "brightness": 0.2}}
    assert validate_config(_config(display=display)) == []


@pytest.mark.parametrize("value", [{}, "weather", 5, None])
def test_app_that_is_not_a_list_is_an_error(value):
    config = _config()
    config["app"] = value
    assert validate_config(config) == [("app", "must be a list")]


def test_an_entry_that_is_not_an_object_is_an_error_at_its_position():
    assert validate_config(_config("weather")) == [("app[0]", "must be an object")]


def test_an_entry_without_a_type_is_an_error():
    assert ("app[0].type", "is required") in validate_config(_config({"location": "London,UK"}))


def test_an_unknown_type_is_reported_with_the_type_in_the_message():
    errors = _messages(validate_config(_config({"type": "toaster"})))
    assert "Unknown app type" in errors["app[0]"] and "toaster" in errors["app[0]"]


def test_a_missing_required_key_is_reported_at_that_key():
    entry = {key: value for key, value in STATION.items() if key != "station_id"}
    assert ("app[0].station_id", "is required") in validate_config(_config(entry))


def test_an_app_own_check_is_reported_with_its_message():
    errors = _messages(validate_config(_config(dict(STATION, direction=""))))
    assert "direction" in errors["app[0]"]


def test_a_named_entry_is_reported_by_its_name_and_an_unnamed_one_by_position():
    bad_named = dict(STATION, name="southfields", direction="")
    bad_unnamed = dict(STATION, direction="")
    errors = validate_config(_config(WEATHER, bad_unnamed, bad_named))
    assert _paths(errors) == ["app[1]", "app.southfields"]


def test_every_error_is_reported_not_only_the_first():
    errors = validate_config(
        _config(
            {"type": "toaster"},
            WEATHER,
            {"type": "bus", "stop_id": "1"},
            display={"brightness": 9},
            local_clock={"tz": "Mars/Base", "label": "M"},
        )
    )
    assert set(_paths(errors)) == {"local_clock.tz", "display.brightness", "app[0]", "app[2].line"}


def test_errors_come_in_a_fixed_order_sections_first_then_apps_in_list_order():
    errors = validate_config(_config({"type": "toaster"}, {"type": "bus", "stop_id": "1"}, display={"brightness": 9}))
    assert _paths(errors) == ["display.brightness", "app[0]", "app[1].line"]


@pytest.mark.parametrize("name", ["a", "south-fields", "gh-strip", "3d", "a1-b2-c3"])
def test_a_good_name_is_valid(name):
    assert validate_config(_config(dict(WEATHER, name=name))) == []


@pytest.mark.parametrize("name", ["", "Has Caps", "-lead", "a b", "under_score", "dot.ted", "é", 5, None, ["x"]])
def test_a_bad_name_is_an_error_at_the_name(name):
    errors = validate_config(_config(dict(WEATHER, name=name)))
    assert _paths(errors) == ["app[0].name"]
    assert "lowercase letters, digits and hyphens" in errors[0][1]


def test_a_duplicate_name_is_an_error_at_the_second_entry_and_points_at_the_first():
    errors = _messages(
        validate_config(_config(dict(WEATHER, name="a"), dict(WEATHER, name="b"), dict(WEATHER, name="a")))
    )
    assert list(errors) == ["app[2].name"]
    assert "app[0]" in errors["app[2].name"]


def test_the_old_name_cycle_is_accepted_and_paths_use_it():
    config = _config()
    config["cycle"] = [{"type": "toaster"}]
    del config["app"]
    assert _paths(validate_config(config)) == ["cycle[0]"]


def test_having_both_app_and_cycle_is_an_error_at_cycle_and_app_is_still_checked():
    config = _config({"type": "toaster"})
    config["cycle"] = [WEATHER]
    errors = validate_config(config)
    assert _paths(errors) == ["cycle", "app[0]"]
    assert '"cycle"' in errors[0][1] and '"app"' in errors[0][1]


@pytest.mark.parametrize(
    "entry",
    [
        {"type": "wifi_qr", "ssid": "x" * 60, "password": "correct-horse-battery"},  # ssid too long
        {"type": "wifi_qr", "ssid": "GuestNet", "password": "pw-77"},  # password too short
        {"type": "wifi_qr", "ssid": "GuestNet", "password": "y" * 70},  # password too long
        {"type": "wifi_qr", "ssid": "z" * 30, "password": "q" * 40, "security": "nope"},
    ],
)
def test_no_error_message_contains_the_wifi_password(entry):
    errors = validate_config(_config(entry))
    assert errors
    assert all(entry["password"] not in message for _, message in errors)


def test_the_errors_are_pairs_of_text():
    errors = validate_config(_config({"type": "toaster"}, display={"brightness": 9}))
    assert errors and all(isinstance(path, str) and isinstance(message, str) for path, message in errors)


@pytest.mark.parametrize("tz", [["Europe/London"], {}, 5, None, 1.5])
def test_a_local_clock_timezone_that_is_not_text_is_an_error_and_never_an_exception(tz):
    errors = validate_config(_config(local_clock={"tz": tz, "label": "LDN"}))
    assert errors == [("local_clock.tz", "must be text")]


@pytest.mark.parametrize("label", [5, None, ["LDN"], {}])
def test_a_local_clock_label_that_is_not_text_is_an_error(label):
    assert ("local_clock.label", "must be text") in validate_config(_config(local_clock={"tz": "UTC", "label": label}))


@pytest.mark.parametrize("key", ["app_cycle_interval", "animation_fps"])
@pytest.mark.parametrize("value", ["abc", "10", None, 0, -1, 0.5, True, [10], float("inf"), float("nan")])
def test_a_display_rate_that_the_board_could_not_use_is_an_error(key, value):
    errors = validate_config(_config(display={key: value}))
    assert errors == [("display." + key, "must be a number of 1 or more")]


@pytest.mark.parametrize("key", ["app_cycle_interval", "animation_fps"])
@pytest.mark.parametrize("value", [1, 10, 60, 2.5])
def test_a_usable_display_rate_is_valid(key, value):
    assert validate_config(_config(display={key: value})) == []


@pytest.mark.parametrize("key", ["off_start_hour", "off_end_hour"])
@pytest.mark.parametrize("value", [24, -1, "22", 1.5, True, [3]])
def test_an_off_hour_that_is_not_a_whole_hour_is_an_error(key, value):
    errors = validate_config(_config(display={key: value}))
    assert errors == [("display." + key, "must be a whole number of hours from 0 to 23, or null")]


@pytest.mark.parametrize("value", [None, 0, 7, 23])
def test_an_off_hour_of_null_or_0_to_23_is_valid(value):
    assert validate_config(_config(display={"off_start_hour": value, "off_end_hour": value})) == []


@pytest.mark.parametrize("value", ["x", 0, -5, True, [3], float("inf"), float("nan")])
def test_an_entry_cycle_seconds_that_is_not_a_positive_number_is_an_error(value):
    errors = validate_config(_config(dict(WEATHER, name="london", cycle_seconds=value)))
    assert errors == [("app.london.cycle_seconds", "must be a number of seconds above 0")]


@pytest.mark.parametrize("value", [None, 1, 5, 2.5])
def test_an_entry_cycle_seconds_that_is_a_positive_number_or_null_is_valid(value):
    assert validate_config(_config(dict(WEATHER, cycle_seconds=value))) == []


@pytest.mark.parametrize("days", [5, "FUNDAY", ["MON", 3], "MON;TUE", {"MON": 1}, ["mon"]])
def test_an_entry_with_a_bad_active_days_is_an_error(days):
    errors = validate_config(_config(dict(WEATHER, active_days=days)))
    assert [path for path, _ in errors] == ["app[0].active_days"]
    assert "MON to SUN" in errors[0][1]


@pytest.mark.parametrize("days", [None, [], "", ["MON", "TUE"], "MON,TUE", "MON, TUE", "SUN"])
def test_an_entry_with_good_or_empty_active_days_is_valid(days):
    assert validate_config(_config(dict(WEATHER, active_days=days))) == []


@pytest.mark.parametrize("key", ["active_start_hour", "active_end_hour"])
@pytest.mark.parametrize("value", [24, -1, "9", 1.5, True])
def test_an_entry_with_a_bad_active_hour_is_an_error(key, value):
    errors = validate_config(_config(dict(WEATHER, **{key: value})))
    assert errors == [("app[0]." + key, "must be a whole number of hours from 0 to 23, or null")]


def test_an_entry_with_good_active_hours_is_valid():
    assert validate_config(_config(dict(WEATHER, active_start_hour=22, active_end_hour=6))) == []


def test_schedule_problems_are_reported_together_with_the_apps_own_problems():
    entry = dict(STATION, direction="", cycle_seconds=0, active_days="FUNDAY")
    errors = validate_config(_config(entry))
    assert [path for path, _ in errors] == ["app[0].cycle_seconds", "app[0].active_days", "app[0]"]


@pytest.mark.parametrize(
    "entry",
    [
        {"type": "wifi_qr", "ssid": "a", "password": "abcdefg\ud800"},
        {"type": "wifi_qr", "ssid": "a\ud800b", "password": "abcdefgh"},
        {"type": "wifi_qr", "ssid": "GuestNet", "password": "pass\ud800word-secret"},
    ],
)
def test_text_that_cannot_be_encoded_gets_a_fixed_message_that_echoes_nothing(entry):
    errors = validate_config(_config(entry))
    assert errors == [
        (
            "app[0]",
            "wifi_qr "
            + ("ssid" if "\ud800" in entry["ssid"] else "ssid or password")
            + " contains characters that cannot be encoded",
        )
    ]
    assert all("\ud800" not in message and entry["password"][:6] not in message for _, message in errors)


def test_a_value_of_the_wrong_type_gets_a_fixed_message_without_the_exception_text():
    errors = validate_config(_config(dict(STATION, label=5), {"type": "world_clock", "tz": ["UTC"], "label": "X"}))
    assert errors == [
        ("app[0]", "has a value of the wrong type"),
        ("app[1]", "has a value of the wrong type"),
    ]


@pytest.mark.parametrize(
    "exception", [TypeError("secret"), AttributeError("secret"), IndexError("secret"), OverflowError("secret")]
)
def test_other_exceptions_from_an_app_are_a_fixed_message_too(mocker, exception):
    mocker.patch("matrix_apps.core.config_validation.build_app", side_effect=exception)
    assert validate_config(_config(WEATHER)) == [("app[0]", "has a value of the wrong type")]


def test_an_encoding_error_from_an_app_is_a_fixed_message(mocker):
    error = UnicodeEncodeError("utf-8", "secret\ud800", 6, 7, "surrogates not allowed")
    mocker.patch("matrix_apps.core.config_validation.build_app", side_effect=error)
    assert validate_config(_config(WEATHER)) == [("app[0]", "has text that cannot be encoded")]


def test_a_missing_library_names_the_library(mocker):
    mocker.patch("matrix_apps.core.config_validation.build_app", side_effect=ImportError("no", name="adafruit_miniqr"))
    assert validate_config(_config(WEATHER)) == [("app[0]", "needs a library that is not installed: adafruit_miniqr")]


def test_a_missing_library_without_a_name_is_still_reported(mocker):
    mocker.patch("matrix_apps.core.config_validation.build_app", side_effect=ImportError("no"))
    assert validate_config(_config(WEATHER)) == [("app[0]", "needs a library that is not installed")]


def test_a_key_error_with_no_key_does_not_raise(mocker):
    mocker.patch("matrix_apps.core.config_validation.build_app", side_effect=KeyError())
    assert validate_config(_config(WEATHER)) == [("app[0]", "is missing a required setting")]


def test_a_number_too_large_to_be_a_float_in_the_json_is_refused_like_any_other_bad_rate():
    config = json.loads('{"local_clock": {"tz": "UTC", "label": "U"}, "display": {"animation_fps": 1e400}}')
    assert validate_config(config) == [("display.animation_fps", "must be a number of 1 or more")]


@pytest.mark.parametrize("label", [5, None, ["NY"]])
def test_a_world_clock_label_that_is_not_text_is_an_error_since_the_display_loop_would_fail_on_it(label):
    entry = {"type": "world_clock", "tz": "America/New_York", "label": label}
    assert validate_config(_config(entry)) == [("app[0]", "world_clock label must be text")]


@pytest.mark.parametrize("hostname", ["matrix-display", "a", "m1", "A-b", "x" * 63, ""])
def test_a_usable_hostname_is_valid(hostname):
    assert validate_config(_config(hostname=hostname)) == []


@pytest.mark.parametrize("hostname", ["a b", "-lead", "trail-", "under_score", "dot.ted", "x" * 64, "é"])
def test_a_hostname_that_the_radio_could_refuse_is_an_error(hostname):
    errors = validate_config(_config(hostname=hostname))
    assert [path for path, _ in errors] == ["hostname"]
    assert "letters, digits and hyphens" in errors[0][1]


def test_schedule_problems_are_reported_even_when_the_entry_has_no_type():
    errors = validate_config(_config({"cycle_seconds": 0}))
    assert errors == [("app[0].cycle_seconds", "must be a number of seconds above 0"), ("app[0].type", "is required")]


def test_a_type_that_is_not_text_is_reported_not_raised():
    assert validate_config(_config({"type": ["weather"]})) == [("app[0]", "has a value of the wrong type")]


@pytest.mark.parametrize("token", ["x" * 16, "a-long-enough-shared-secret"])
def test_a_usable_control_token_is_valid(token):
    assert validate_config(_config(control_api={"token": token, "port": 5000})) == []


@pytest.mark.parametrize(
    ("token", "message"),
    [
        ("short", "must be at least 16 characters"),
        ("x" * 15, "must be at least 16 characters"),
        (5, "must be text"),
        (None, "must be text"),
    ],
)
def test_a_control_token_that_is_not_usable_is_an_error_since_the_api_would_not_start(token, message):
    assert validate_config(_config(control_api={"token": token})) == [("control_api.token", message)]


def test_a_control_api_without_a_token_is_valid_since_the_api_is_then_simply_off():
    assert validate_config(_config(control_api={"port": 5000})) == []


@pytest.mark.parametrize("port", [True, "5000", 0, 70000, -1, 5.5, None])
def test_a_control_port_that_is_not_a_port_number_is_an_error(port):
    assert validate_config(_config(control_api={"port": port})) == [
        ("control_api.port", "must be a whole number from 1 to 65535")
    ]


@pytest.mark.parametrize("value", [True, False])
def test_usb_edit_accepts_true_and_false(value):
    assert validate_config(_config(usb_edit=value)) == []


@pytest.mark.parametrize("value", ["yes", 1, None, []])
def test_usb_edit_must_be_true_or_false(value):
    assert ("usb_edit", "must be true or false") in validate_config(_config(usb_edit=value))


@pytest.mark.parametrize(
    "update",
    [{}, {"enabled": False}, {"enabled": True, "repo": "a1ecbr0wn/matrix"}, {"repo": "my-fork/matrix.board_2"}],
)
def test_a_valid_update_section_is_accepted(update):
    assert validate_config(_config(update=update)) == []


@pytest.mark.parametrize("enabled", ["yes", 1, None, "true"])
def test_update_enabled_must_be_true_or_false(enabled):
    assert validate_config(_config(update={"enabled": enabled})) == [("update.enabled", "must be true or false")]


@pytest.mark.parametrize(
    "repo", ["matrix", "a/b/c", "/matrix", "owner/", "own er/matrix", "owner/ma?trix", 5, None, ""]
)
def test_update_repo_must_be_owner_slash_name(repo):
    errors = validate_config(_config(update={"repo": repo}))
    assert errors == [("update.repo", "must be a GitHub repository as owner/name")]


def test_stock_entries_are_valid_with_their_settings():
    config = _config(
        {"type": "stock_chart", "symbol": "^GSPC", "label": "SP500", "show": "change"},
        {"type": "stock_list", "symbols": ["TSLA", "VOD.L", {"symbol": "GBPUSD=X", "label": "GBP"}], "mode": "strip"},
    )
    assert validate_config(config) == []


def test_a_stock_chart_without_a_symbol_is_required_and_a_bad_show_is_reported_with_its_message():
    assert ("app[0].symbol", "is required") in validate_config(_config({"type": "stock_chart"}))
    errors = _messages(validate_config(_config({"type": "stock_chart", "symbol": "TSLA", "show": "both"})))
    assert "show" in errors["app[0]"]


def test_a_stock_list_with_the_wrong_number_of_symbols_is_reported_with_its_message():
    errors = _messages(validate_config(_config({"type": "stock_list", "symbols": ["TSLA"]})))
    assert "2 to 3" in errors["app[0]"]
    errors = _messages(validate_config(_config({"type": "stock_list", "symbols": ["A"], "mode": "full"})))
    assert "2 to 4" in errors["app[0]"]


def test_a_stock_list_with_too_many_symbols_is_valid_because_the_extra_are_cut():
    assert validate_config(_config({"type": "stock_list", "symbols": ["A", "B", "C", "D", "E"], "mode": "full"})) == []
