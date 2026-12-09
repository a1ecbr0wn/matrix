import json
import os

import pytest

from matrix_apps.core import config_store
from matrix_apps.core.config_store import (
    MINIMAL_CONFIG,
    ConfigWriteError,
    load_startup_config,
    save_config,
)

GOOD = {"local_clock": {"tz": "UTC", "label": "UTC"}, "app": []}
OTHER = {"local_clock": {"tz": "Europe/London", "label": "LDN"}, "app": []}


def _write(path, value):
    path.write_text(value if isinstance(value, str) else json.dumps(value))


def _read(path):
    return json.loads(path.read_text())


def _no_errors(config):
    return []


def _always_errors(config):
    return [("app[0]", "bad"), ("display.brightness", "worse")]


# --- save_config


def test_save_writes_the_new_file_and_keeps_the_previous_one_as_the_backup(tmp_path):
    path = tmp_path / "config.json"
    _write(path, GOOD)
    save_config(OTHER, str(path))
    assert _read(path) == OTHER
    assert _read(tmp_path / "config.json.bak") == GOOD


def test_save_leaves_no_temporary_file_behind(tmp_path):
    path = tmp_path / "config.json"
    _write(path, GOOD)
    save_config(OTHER, str(path))
    assert sorted(os.listdir(tmp_path)) == ["config.json", "config.json.bak"]


def test_save_to_a_missing_file_makes_it_and_no_backup(tmp_path):
    path = tmp_path / "config.json"
    save_config(OTHER, str(path))
    assert _read(path) == OTHER
    assert not (tmp_path / "config.json.bak").exists()


def test_save_replaces_an_older_backup(tmp_path):
    path = tmp_path / "config.json"
    _write(path, GOOD)
    _write(tmp_path / "config.json.bak", {"old": True})
    save_config(OTHER, str(path))
    assert _read(tmp_path / "config.json.bak") == GOOD


def test_save_can_leave_the_backup_alone(tmp_path):
    path = tmp_path / "config.json"
    _write(path, "{ this is broken")
    _write(tmp_path / "config.json.bak", GOOD)
    save_config(OTHER, str(path), backup=False)
    assert _read(path) == OTHER
    assert _read(tmp_path / "config.json.bak") == GOOD


def test_a_flash_that_cannot_be_written_is_reported_and_leaves_the_files_as_they_were(tmp_path, mocker):
    path = tmp_path / "config.json"
    _write(path, GOOD)
    real_open = open

    def refuse_writes(file, mode="r", *args, **kwargs):
        if "w" in mode:
            raise OSError(30, "Read-only filesystem")
        return real_open(file, mode, *args, **kwargs)

    mocker.patch("builtins.open", refuse_writes)
    with pytest.raises(ConfigWriteError, match="read-only") as caught:
        save_config(OTHER, str(path))
    assert (
        str(caught.value) == "the flash is read-only: the drive is set up for editing from a computer "
        "(usb_edit, or the button held at power-up)"
    )
    mocker.stopall()
    assert _read(path) == GOOD
    assert sorted(os.listdir(tmp_path)) == ["config.json"]


def test_another_write_failure_is_reported_with_its_error_number(tmp_path, mocker):
    mocker.patch("builtins.open", side_effect=OSError(28, "No space left"))
    with pytest.raises(ConfigWriteError) as caught:
        save_config(OTHER, str(tmp_path / "config.json"))
    assert "28" in str(caught.value) and "read-only" not in str(caught.value)


def _fail_renaming_the_new_file(mocker):
    real_rename = os.rename

    def rename(source, target):
        if str(source).endswith(".new"):
            raise OSError(5, "Input/output error")
        return real_rename(source, target)

    mocker.patch.object(config_store.os, "rename", rename)


def test_a_failure_in_the_final_rename_puts_the_previous_file_back_and_keeps_the_new_one(tmp_path, mocker):
    path = tmp_path / "config.json"
    _write(path, GOOD)
    _fail_renaming_the_new_file(mocker)
    with pytest.raises(ConfigWriteError):
        save_config(OTHER, str(path))
    assert _read(path) == GOOD
    assert _read(tmp_path / "config.json.new") == OTHER
    assert not (tmp_path / "config.json.bak").exists()


def test_a_failure_in_the_final_rename_without_a_backup_still_keeps_the_new_file(tmp_path, mocker):
    path = tmp_path / "config.json"
    _write(path, "{ broken")
    _fail_renaming_the_new_file(mocker)
    with pytest.raises(ConfigWriteError):
        save_config(OTHER, str(path), backup=False)
    assert _read(tmp_path / "config.json.new") == OTHER


def test_a_failure_before_the_swap_leaves_the_current_file_and_removes_the_new_one(tmp_path, mocker):
    path = tmp_path / "config.json"
    _write(path, GOOD)
    mocker.patch.object(config_store.os, "rename", side_effect=OSError(28, "No space left"))
    with pytest.raises(ConfigWriteError):
        save_config(OTHER, str(path))
    mocker.stopall()
    assert _read(path) == GOOD
    assert sorted(os.listdir(tmp_path)) == ["config.json"]


def test_the_error_never_quotes_the_configuration(tmp_path, mocker):
    mocker.patch("builtins.open", side_effect=OSError(5, "secret-token-value"))
    with pytest.raises(ConfigWriteError) as caught:
        save_config({"control_api": {"token": "secret-token-value"}}, str(tmp_path / "config.json"))
    assert "secret-token-value" not in str(caught.value)


# --- load_startup_config


def test_a_valid_file_is_used_and_the_state_is_ok(tmp_path):
    _write(tmp_path / "config.json", GOOD)
    assert load_startup_config(_no_errors, str(tmp_path / "config.json")) == (GOOD, "ok", None)


def test_a_missing_file_falls_back_to_the_backup(tmp_path):
    _write(tmp_path / "config.json.bak", OTHER)
    lines = []
    config, state, error = load_startup_config(_no_errors, str(tmp_path / "config.json"), log=lines.append)
    assert (config, state) == (OTHER, "fallback")
    assert error == "config.json is missing"
    assert lines == ["config: config.json is missing, using the fallback"]


def test_a_file_that_is_not_json_falls_back_and_the_reason_does_not_quote_it(tmp_path):
    _write(tmp_path / "config.json", "{ secret-token-value")
    _write(tmp_path / "config.json.bak", OTHER)
    config, state, error = load_startup_config(_no_errors, str(tmp_path / "config.json"))
    assert (config, state, error) == (OTHER, "fallback", "config.json is not valid JSON")


def test_a_file_that_cannot_be_read_falls_back(tmp_path, mocker):
    _write(tmp_path / "config.json", GOOD)
    _write(tmp_path / "config.json.bak", OTHER)
    real_open = open

    def fail_for_the_main_file(file, *args, **kwargs):
        if str(file).endswith("config.json"):
            raise OSError(5, "Input/output error")
        return real_open(file, *args, **kwargs)

    mocker.patch("builtins.open", fail_for_the_main_file)
    assert load_startup_config(_no_errors, str(tmp_path / "config.json")) == (
        OTHER,
        "fallback",
        "config.json cannot be read",
    )


def test_a_file_that_fails_validation_falls_back_naming_the_first_problem_and_how_many_more(tmp_path):
    _write(tmp_path / "config.json", GOOD)
    _write(tmp_path / "config.json.bak", OTHER)
    calls = []

    def validate(config):
        calls.append(config)
        return _always_errors(config) if config == GOOD else []

    config, state, error = load_startup_config(validate, str(tmp_path / "config.json"))
    assert (config, state) == (OTHER, "fallback")
    assert error == "config.json is invalid: app[0] bad (and 1 more)"
    assert calls == [GOOD, OTHER]


def test_one_problem_is_named_without_a_count(tmp_path):
    _write(tmp_path / "config.json", GOOD)
    _write(tmp_path / "config.json.bak", OTHER)
    _, _, error = load_startup_config(
        lambda c: [("display.brightness", "must be 0 to 1")] if c == GOOD else [], str(tmp_path / "config.json")
    )
    assert error == "config.json is invalid: display.brightness must be 0 to 1"


def test_a_long_reason_is_cut_so_that_it_fits_a_log_line(tmp_path):
    _write(tmp_path / "config.json", GOOD)
    _write(tmp_path / "config.json.bak", OTHER)
    _, _, error = load_startup_config(
        lambda c: [("app[0]", "x" * 500)] if c == GOOD else [], str(tmp_path / "config.json")
    )
    assert len(error) <= 160


def test_when_both_files_fail_a_minimal_clock_only_configuration_runs_and_both_reasons_are_given(tmp_path):
    _write(tmp_path / "config.json", "{ nope")
    lines = []
    config, state, error = load_startup_config(_no_errors, str(tmp_path / "config.json"), log=lines.append)
    assert config == MINIMAL_CONFIG and state == "fallback"
    assert error == "config.json is not valid JSON; config.json.bak is missing; no usable configuration"
    assert lines == [
        "config: config.json is not valid JSON, using the fallback",
        "config: config.json.bak is missing, no usable configuration",
    ]


TOKEN = "a-long-enough-shared-secret"


def test_the_minimal_configuration_keeps_the_token_of_a_file_that_parses_but_is_invalid_so_the_api_can_run(tmp_path):
    _write(tmp_path / "config.json", dict(GOOD, control_api={"token": TOKEN, "port": 8080}))
    config, _, _ = load_startup_config(_always_errors, str(tmp_path / "config.json"))
    assert config == dict(MINIMAL_CONFIG, control_api={"token": TOKEN, "port": 8080})


def test_the_token_is_taken_from_the_backup_when_the_main_file_is_not_json(tmp_path):
    _write(tmp_path / "config.json", "{ nope")
    _write(tmp_path / "config.json.bak", dict(OTHER, control_api={"token": TOKEN}))
    config, _, _ = load_startup_config(_always_errors, str(tmp_path / "config.json"))
    assert config["control_api"] == {"token": TOKEN}


@pytest.mark.parametrize("control_api", [{}, {"token": "short"}, {"token": 5}, "x", None, []])
def test_a_token_that_is_not_usable_is_not_carried_over(tmp_path, control_api):
    _write(tmp_path / "config.json", dict(GOOD, control_api=control_api))
    config, _, _ = load_startup_config(_always_errors, str(tmp_path / "config.json"))
    assert config == MINIMAL_CONFIG


def test_a_port_that_is_not_usable_is_not_carried_over(tmp_path):
    _write(tmp_path / "config.json", dict(GOOD, control_api={"token": TOKEN, "port": "http"}))
    config, _, _ = load_startup_config(_always_errors, str(tmp_path / "config.json"))
    assert config["control_api"] == {"token": TOKEN}


def test_the_carried_token_is_never_in_the_log_or_the_reason(tmp_path):
    _write(tmp_path / "config.json", dict(GOOD, control_api={"token": TOKEN}))
    lines = []
    _, _, error = load_startup_config(_always_errors, str(tmp_path / "config.json"), log=lines.append)
    assert TOKEN not in error and all(TOKEN not in line for line in lines)


def test_the_minimal_configuration_is_itself_valid_and_is_not_shared_between_callers(tmp_path):
    from matrix_apps.core.config_validation import validate_config

    assert validate_config(MINIMAL_CONFIG) == []
    first = load_startup_config(_no_errors, str(tmp_path / "config.json"))[0]
    first["app"].append("x")
    assert load_startup_config(_no_errors, str(tmp_path / "config.json"))[0] == MINIMAL_CONFIG


def test_the_backup_is_validated_too(tmp_path):
    _write(tmp_path / "config.json", "{ nope")
    _write(tmp_path / "config.json.bak", OTHER)
    config, _, error = load_startup_config(_always_errors, str(tmp_path / "config.json"))
    assert config == MINIMAL_CONFIG
    assert error.startswith("config.json is not valid JSON; config.json.bak is invalid: app[0] bad")


def test_a_file_that_holds_json_that_is_not_an_object_is_passed_to_validation(tmp_path):
    _write(tmp_path / "config.json", "[1, 2]")
    seen = []
    load_startup_config(
        lambda c: seen.append(c) or [("", "the configuration must be an object")], str(tmp_path / "config.json")
    )
    assert seen[0] == [1, 2]


def test_start_up_uses_a_complete_new_file_left_by_a_power_cut_in_the_swap(tmp_path):
    # config.json was moved to the backup and the power went before the new file was renamed into place.
    _write(tmp_path / "config.json.bak", GOOD)
    _write(tmp_path / "config.json.new", OTHER)
    lines = []
    config, state, error = load_startup_config(_no_errors, str(tmp_path / "config.json"), log=lines.append)
    assert (config, state, error) == (OTHER, "fallback", "config.json is missing")
    assert lines == ["config: config.json is missing, using the fallback"]


def test_the_new_file_is_only_looked_at_when_config_json_is_missing(tmp_path):
    _write(tmp_path / "config.json", "{ nope")
    _write(tmp_path / "config.json.new", OTHER)
    _write(tmp_path / "config.json.bak", GOOD)
    config, _, _ = load_startup_config(_no_errors, str(tmp_path / "config.json"))
    assert config == GOOD


def test_a_new_file_that_is_not_usable_falls_through_to_the_backup(tmp_path):
    _write(tmp_path / "config.json.new", "{ half written")
    _write(tmp_path / "config.json.bak", GOOD)
    assert load_startup_config(_no_errors, str(tmp_path / "config.json"))[0] == GOOD


def test_a_file_that_is_not_text_falls_back(tmp_path):
    (tmp_path / "config.json").write_bytes(b"\xff\xfe\x00garbage")
    _write(tmp_path / "config.json.bak", OTHER)
    assert load_startup_config(_no_errors, str(tmp_path / "config.json")) == (
        OTHER,
        "fallback",
        "config.json cannot be read",
    )


@pytest.mark.parametrize(
    "error", [ValueError("x"), TypeError("x"), KeyError("x"), AttributeError("x"), RuntimeError("x"), MemoryError()]
)
def test_a_check_that_fails_outright_is_a_reason_naming_only_the_error_type_and_falls_back(tmp_path, error):
    _write(tmp_path / "config.json", GOOD)
    _write(tmp_path / "config.json.bak", OTHER)

    def validate(config):
        if config == GOOD:
            raise error
        return []

    config, state, reason = load_startup_config(validate, str(tmp_path / "config.json"))
    assert (config, state) == (OTHER, "fallback")
    assert reason == f"config.json could not be checked ({type(error).__name__})"


def test_a_file_too_deeply_nested_to_parse_falls_back(tmp_path, mocker):
    _write(tmp_path / "config.json", GOOD)
    _write(tmp_path / "config.json.bak", OTHER)
    real_loads = json.loads
    mocker.patch.object(
        config_store.json,
        "loads",
        lambda text: (_ for _ in ()).throw(RuntimeError()) if "UTC" in text else real_loads(text),
    )
    config, state, reason = load_startup_config(_no_errors, str(tmp_path / "config.json"))
    assert (config, state, reason) == (OTHER, "fallback", "config.json is not valid JSON")


@pytest.mark.parametrize("error", [MemoryError(), RuntimeError("deep"), TypeError("x")])
def test_a_failure_that_is_not_an_os_error_while_writing_is_a_write_error_and_leaves_no_partial_file(
    tmp_path, mocker, error
):
    path = tmp_path / "config.json"
    _write(path, GOOD)
    mocker.patch.object(config_store.json, "dumps", side_effect=error)
    with pytest.raises(ConfigWriteError):
        save_config(OTHER, str(path))
    assert sorted(os.listdir(tmp_path)) == ["config.json"]


@pytest.mark.parametrize("error", [MemoryError(), RuntimeError("deep")])
def test_a_failure_that_is_not_an_os_error_during_the_swap_is_a_write_error_and_the_old_file_survives(
    tmp_path, mocker, error
):
    path = tmp_path / "config.json"
    _write(path, GOOD)
    real_rename = os.rename

    def rename(source, target):
        if str(source).endswith(".new"):
            raise error
        return real_rename(source, target)

    mocker.patch.object(config_store.os, "rename", rename)
    with pytest.raises(ConfigWriteError):
        save_config(OTHER, str(path))
    assert _read(path) == GOOD
    assert _read(tmp_path / "config.json.new") == OTHER
