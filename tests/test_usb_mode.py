"""Tests for usb_mode.usb_editable: when boot.py leaves the flash editable from a computer."""

import json

import pytest

from matrix_apps.core.usb_mode import usb_editable


def test_the_flash_stays_usb_editable_while_the_button_is_held():
    assert usb_editable(True, json.dumps({"usb_edit": False})) is True


def test_the_flash_stays_usb_editable_when_the_config_asks_for_it():
    assert usb_editable(False, json.dumps({"usb_edit": True})) is True


@pytest.mark.parametrize("config", [{}, {"usb_edit": False}, {"usb_edit": "yes"}, {"usb_edit": 1}, {"usb_edit": None}])
def test_the_board_takes_the_flash_when_the_config_does_not_ask_for_usb_editing(config):
    assert usb_editable(False, json.dumps(config)) is False


@pytest.mark.parametrize("text", [None, "", "{not json", "[]", "5", "null", "true", "\"yes\"", '{"usb_edit": true'])
def test_the_flash_stays_usb_editable_when_the_config_cannot_be_used(text):
    assert usb_editable(False, text) is True
