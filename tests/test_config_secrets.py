import copy

import pytest

from matrix_apps.core.config_secrets import HIDDEN, mask_config, restore_hidden

TOKEN = "a-long-enough-shared-secret"


def _config():
    return {
        "api_keys": {"tfl": "tfl-secret", "owm": "owm-secret"},
        "control_api": {"token": TOKEN, "port": 5000},
        "app": [
            {"name": "guest-wifi", "type": "wifi_qr", "ssid": "Guest", "password": "wifi-secret"},
            {"type": "weather", "location": "London,UK"},
            {"type": "wifi_qr", "ssid": "Other", "password": "other-secret"},
        ],
    }


def test_mask_hides_every_key_and_the_token_but_not_a_wifi_qr_password():
    masked = mask_config(_config())
    assert masked["api_keys"] == {"tfl": HIDDEN, "owm": HIDDEN}
    assert masked["control_api"] == {"token": HIDDEN, "port": 5000}
    assert [entry.get("password") for entry in masked["app"]] == ["wifi-secret", None, "other-secret"]


def test_mask_leaves_everything_else_as_it_was():
    masked = mask_config(_config())
    assert masked["app"][0]["ssid"] == "Guest" and masked["app"][1] == {"type": "weather", "location": "London,UK"}


def test_mask_does_not_change_the_configuration_or_share_its_containers():
    config = _config()
    before = copy.deepcopy(config)
    masked = mask_config(config)
    assert config == before
    masked["app"][1]["location"] = "changed"
    masked["api_keys"]["new"] = "x"
    assert config == before


def test_mask_leaves_a_secret_that_is_not_set_as_it_is():
    config = {"api_keys": {"tfl": "", "owm": None}, "control_api": {}}
    assert mask_config(config) == config


@pytest.mark.parametrize("config", [{}, {"api_keys": []}, {"control_api": "x"}, {"app": "x"}, {"app": [5, None, "x"]}])
def test_mask_copes_with_a_configuration_that_is_not_the_usual_shape(config):
    assert mask_config(config) == config


def test_mask_does_not_hide_a_wifi_qr_password_because_the_panel_shows_it_anyway():
    config = {"cycle": [{"type": "wifi_qr", "ssid": "G", "password": "guest-pw"}]}
    assert mask_config(config) == config


def test_mask_of_something_that_is_not_an_object_is_returned_unchanged():
    assert mask_config([1, 2]) == [1, 2]


def test_restore_puts_the_running_values_back_where_the_placeholder_is_sent():
    running = _config()
    new = mask_config(running)
    restored, errors = restore_hidden(new, running)
    assert errors == []
    assert restored == running


def test_restore_takes_a_new_value_for_a_secret_that_is_changed():
    running = _config()
    new = mask_config(running)
    new["api_keys"]["tfl"] = "brand-new"
    restored, errors = restore_hidden(new, running)
    assert errors == []
    assert restored["api_keys"] == {"tfl": "brand-new", "owm": "owm-secret"}


def test_restore_refuses_a_placeholder_that_has_nothing_to_stand_for():
    running = _config()
    new = mask_config(running)
    new["api_keys"]["brand-new-key"] = HIDDEN
    _, errors = restore_hidden(new, running)
    assert errors == [("api_keys.brand-new-key", "has no value to keep")]


def test_restore_refuses_a_placeholder_for_the_token_when_there_is_no_token_running():
    _, errors = restore_hidden({"control_api": {"token": HIDDEN}}, {})
    assert errors == [("control_api.token", "has no value to keep")]


def test_restore_does_not_change_its_inputs():
    running = _config()
    new = mask_config(running)
    new_before, running_before = copy.deepcopy(new), copy.deepcopy(running)
    restore_hidden(new, running)
    assert new == new_before and running == running_before


def test_restore_leaves_the_placeholder_text_alone_outside_a_secret_place():
    new = {"app": [{"type": "weather", "location": HIDDEN}], "hostname": HIDDEN}
    restored, errors = restore_hidden(new, {})
    assert errors == [] and restored == new


@pytest.mark.parametrize("new", [[], "x", 5, None, {"api_keys": 5, "control_api": [], "app": {}}, {"app": [1, "x"]}])
def test_restore_copes_with_input_that_is_not_the_usual_shape(new):
    restored, errors = restore_hidden(new, _config())
    assert errors == [] and restored == new


