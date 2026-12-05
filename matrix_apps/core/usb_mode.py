import json


def usb_editable(button_held, config_text):
    """Whether boot.py leaves the flash writable for a computer, which makes it read-only for the board.

    True when the button is held, when the configuration in config_text is an object with usb_edit set to true, or
    when config_text is None or cannot be used (not valid JSON, nested too deeply, too large, or not an object), so
    that a broken config.json can never lock the owner out of the drive. False otherwise: the board takes the flash,
    which lets the control API save the configuration, and a computer can read the drive but not write to it.
    """
    if button_held:
        return True
    if config_text is None:
        return True
    try:
        config = json.loads(config_text)
    except (TypeError, ValueError, RuntimeError, MemoryError):
        return True
    if not isinstance(config, dict):
        return True
    return config.get("usb_edit") is True
