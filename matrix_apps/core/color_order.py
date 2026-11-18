"""Channel order of the panel, so apps keep designing in plain 0xRRGGBB colours.

Some panels show the channels they are sent in a different order. display.color_mode names that order:
mode[i] is the intended channel ("R", "G" or "B") that the panel shows from the i-th channel sent to it.
"""

COLOR_MODES = ("RGB", "RBG", "GRB", "GBR", "BRG", "BGR")
_SHIFT = {"R": 16, "G": 8, "B": 0}


def check_color_mode(mode):
    """Return mode if it is one of the six channel orderings, else raise ValueError naming it."""
    if mode not in COLOR_MODES:
        raise ValueError("display.color_mode %r is not one of %s" % (mode, ", ".join(COLOR_MODES)))
    return mode


def panel_color(color, mode):
    """Return the 24-bit integer to send to the panel so that it shows `color` as designed.

    The result has the same 0xRRGGBB layout as `color`, but its bytes are in the panel's channel order:
    the i-th byte is the intended channel named by mode[i]. So "RGB" returns color unchanged and "BRG"
    returns the intended (blue, red, green) bytes.
    """
    sent = 0
    for letter in mode:
        sent = (sent << 8) | ((color >> _SHIFT[letter]) & 0xFF)
    return sent


def check_brightness(value):
    """Return value if it is a number from 0.0 (dark) to 1.0 (full), else raise ValueError naming it."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
        raise ValueError("display.brightness %r is not a number from 0.0 to 1.0" % (value,))
    return value


def scale_color(color, brightness):
    """Return the 0xRRGGBB integer `color` with each channel multiplied by brightness (0.0 to 1.0)."""
    scaled = 0
    for shift in (16, 8, 0):
        scaled |= int(((color >> shift) & 0xFF) * brightness + 0.5) << shift
    return scaled
