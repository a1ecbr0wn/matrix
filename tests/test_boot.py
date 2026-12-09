"""Tests for boot.py: which way it leaves the flash at power-up, run against fake board, digitalio and storage
modules."""

import runpy
import sys
import types
from pathlib import Path

import pytest

BOOT = str(Path(__file__).parent.parent / "boot.py")


class Pin:
    """A stand-in for digitalio.DigitalInOut that reads as held (False) or not held (True)."""

    def __init__(self, value, fail=False):
        self.value = value
        self.fail = fail
        self.released = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.released = True

    def switch_to_input(self, pull):
        if self.fail:
            raise RuntimeError("pin busy")


@pytest.fixture
def run_boot(mocker, tmp_path):
    """Run boot.py against fake board, digitalio and storage modules and a config file; returns (remount, pin)."""

    def run(config_text, held=False, pin_fails=False, remount_fails=False, begin_boot=None):
        begin_boot = begin_boot or mocker.Mock(return_value="none")
        run.begin_boot = begin_boot
        pin = Pin(value=not held, fail=pin_fails)
        remount = mocker.Mock(side_effect=OSError("no") if remount_fails else None)
        digitalio = types.SimpleNamespace(DigitalInOut=lambda _pin: pin, Pull=types.SimpleNamespace(UP="up"))
        mocker.patch.dict(
            sys.modules,
            {
                "board": types.SimpleNamespace(BUTTON_UP="up-pin"),
                "digitalio": digitalio,
                "storage": types.SimpleNamespace(remount=remount),
                "recovery": types.SimpleNamespace(begin_boot=begin_boot),
            },
        )
        mocker.patch("time.sleep")
        config = tmp_path / "config.json"
        if config_text is not None:
            config.write_text(config_text)
        real_open = open
        mocker.patch(
            "builtins.open", lambda path, *a, **k: real_open(config if path == "/config.json" else path, *a, **k)
        )
        runpy.run_path(BOOT)
        return remount, pin

    return run


def test_the_board_takes_the_flash_when_nothing_asks_for_usb_editing(run_boot):
    remount, pin = run_boot('{"app": []}')
    remount.assert_called_once_with("/", readonly=False)
    assert pin.released


@pytest.mark.parametrize("config_text", ['{"usb_edit": true}', None, "{not json"])
def test_the_flash_stays_with_the_computer_when_usb_editing_is_asked_for_or_the_config_is_unusable(
    run_boot, config_text
):
    remount, _ = run_boot(config_text)
    remount.assert_not_called()


def test_the_flash_stays_with_the_computer_while_the_button_is_held(run_boot):
    remount, pin = run_boot('{"app": []}', held=True)
    remount.assert_not_called()
    assert pin.released


def test_any_failure_leaves_the_flash_with_the_computer_and_says_so(run_boot, capsys):
    remount, _ = run_boot('{"app": []}', pin_fails=True)
    remount.assert_not_called()
    assert "boot: left the flash to USB" in capsys.readouterr().out


def test_a_failed_remount_is_reported_and_does_not_raise(run_boot, capsys):
    run_boot('{"app": []}', remount_fails=True)
    assert "boot: left the flash to USB" in capsys.readouterr().out


def test_a_boot_counts_against_an_update_that_has_not_confirmed_itself_once_the_board_has_the_flash(run_boot):
    run_boot('{"app": []}')
    run_boot.begin_boot.assert_called_once_with("")


def test_no_update_is_counted_while_the_flash_belongs_to_the_computer(run_boot):
    run_boot('{"usb_edit": true}')
    run_boot.begin_boot.assert_not_called()


def test_a_rollback_is_reported(run_boot, mocker, capsys):
    run_boot('{"app": []}', begin_boot=mocker.Mock(return_value="rolled_back"))
    assert "boot: the new release did not start" in capsys.readouterr().out


@pytest.mark.parametrize(
    "error",
    [OSError("full"), ValueError("bad"), ImportError("gone"), MemoryError(), SyntaxError("broken"), NameError("x")],
)
def test_a_failed_update_check_is_reported_and_leaves_the_flash_with_the_board(run_boot, mocker, capsys, error):
    remount, _ = run_boot('{"app": []}', begin_boot=mocker.Mock(side_effect=error))
    remount.assert_called_once_with("/", readonly=False)
    assert "boot: update check failed" in capsys.readouterr().out
