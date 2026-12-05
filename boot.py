# Runs before the USB drive is set up. Unless the owner has asked to edit over USB, the flash goes to the board so
# that the control API can save the configuration; a computer then sees the drive read-only. An error of the kinds
# caught below, including a failed import, leaves the drive as CircuitPython made it, editable from a computer.
try:
    import time

    import board
    import digitalio
    import storage

    from matrix_apps.core.usb_mode import usb_editable

    with digitalio.DigitalInOut(board.BUTTON_UP) as button:
        button.switch_to_input(pull=digitalio.Pull.UP)
        time.sleep(0.01)  # lets the pull-up settle, so a floating pin is not read as a held button
        held = not button.value
    try:
        with open("/config.json", "r") as f:
            config_text = f.read()
    except (OSError, ValueError, MemoryError):
        config_text = None
    if not usb_editable(held, config_text):
        storage.remount("/", readonly=False)
except (ImportError, OSError, ValueError, TypeError, AttributeError, RuntimeError, MemoryError) as error:
    print(f"boot: left the flash to USB ({error!r})")
