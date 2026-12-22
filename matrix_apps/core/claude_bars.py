"""The Claude usage app's two lines as draw commands, and the check on the percentages the control API is sent.

No board imports. Positions are absolute panel coordinates.
"""

from .draw_commands import CHAR_ADVANCE, Grid, Text
from .layout import BOTTOM_X, MATRIX_WIDTH, ROW1_Y, ROW2_Y

LABEL_COLOR = "#a0a0a0"
PERCENT_COLOR = "#ffffff"
TRACK_COLOR = "#0f3d18"
LOW_COLOR = "#1aff12"
WARN_COLOR = "#ffb000"
HIGH_COLOR = "#ff3030"
# The percentages from which a bar is amber and red.
WARN_FROM = 70
HIGH_FROM = 90
# Shown in place of the percentage when there is none.
NO_VALUE = "--"
# The largest percentage kept: four characters is all the room there is beside a bar.
MAX_PERCENT = 999

BAR_X = 14
BAR_WIDTH = 25
BAR_HEIGHT = 5
# A bar starts one pixel below its line, which centres it on the 7-pixel text.
_BAR_OFFSET = 1
_SIZE = "large"
_KEYS = ("five_hour", "seven_day")


def check_usage(body):
    """Read a PUT /v1/claude-usage body: (percentages, errors).

    percentages is (five_hour, seven_day), each a whole number from 0 to MAX_PERCENT, or None when it is absent or
    null. errors is a list of (path, message), empty when the body is good; percentages is then the one to use, and
    otherwise None.
    """
    if not isinstance(body, dict):
        return None, [("", "must be an object")]
    values = []
    errors = []
    for key in _KEYS:
        value = body.get(key)
        if value is None:
            values.append(None)
        # The comparison is false for NaN and for infinity, which json.loads can both return.
        elif isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value < float("inf"):
            values.append(int(min(value, MAX_PERCENT) + 0.5))
        else:
            errors.append((key, "must be a number of 0 or more, or null"))
    if errors:
        return None, errors
    return tuple(values), []


def bar_color(percent):
    """The fill colour for a percentage: green, amber from WARN_FROM and red from HIGH_FROM. None is green."""
    if percent is None or percent < WARN_FROM:
        return LOW_COLOR
    return WARN_COLOR if percent < HIGH_FROM else HIGH_COLOR


def _bar_rows(percent, layer):
    """One bar as BAR_HEIGHT rows of layer digits: `layer` where it is filled, "1" for the track, and no pixel at the
    four corners, which rounds the ends. None is an empty track."""
    filled = 0 if percent is None else min(BAR_WIDTH, (percent * BAR_WIDTH + 50) // 100)
    middle = layer * filled + "1" * (BAR_WIDTH - filled)
    edge = "0" + middle[1:-1] + "0"
    return [edge] + [middle] * (BAR_HEIGHT - 2) + [edge]


def bars_grid(five_hour, seven_day):
    """Both bars as one Grid, since the hardware renderer keeps a tile for one Grid a frame."""
    gap = ROW2_Y - ROW1_Y - BAR_HEIGHT
    rows = _bar_rows(five_hour, "2") + ["0" * BAR_WIDTH] * gap + _bar_rows(seven_day, "3")
    return Grid(
        x=BAR_X,
        y=ROW1_Y + _BAR_OFFSET,
        rows=rows,
        colors=[None, TRACK_COLOR, bar_color(five_hour), bar_color(seven_day)],
    )


def line_texts(y, label, percent):
    """The label at the left and the percentage at the right edge, or NO_VALUE for None, on the line at `y`."""
    text = NO_VALUE if percent is None else "%d%%" % percent
    # The last character's blank column falls off the panel, so that its lit pixels reach the edge.
    x = MATRIX_WIDTH + 1 - len(text) * CHAR_ADVANCE[_SIZE]
    return [
        Text(x=BOTTOM_X, y=y, text=label, color=LABEL_COLOR, size=_SIZE),
        Text(x=x, y=y, text=text, color=PERCENT_COLOR, size=_SIZE),
    ]
