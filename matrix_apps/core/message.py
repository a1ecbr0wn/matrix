"""The rows of a short message drawn alone on the panel, such as UPDATING or the start-up splash."""

from .draw_commands import Text, centered_x
from .layout import MATRIX_HEIGHT, MATRIX_WIDTH

# The height in pixels of a row of each text size, and the gap between rows.
_HEIGHT = {"large": 7, "small": 5}
_GAP = 3
FIRST_COLOR = "#ffffff"
OTHER_COLOR = "#a0a0a0"
UPDATING = [("UPDATING", "large")]


def splash_lines(release):
    """The lines of the start-up splash: MATRIX over `release` (a tag such as "v0.4.1"), or "dev" when None."""
    return [("MATRIX", "large"), (release or "dev", "small")]


def message_rows(lines):
    """Text commands that draw `lines`, a list of (text, size) pairs, as one block centred on the panel.

    Each row is centred across the panel; the first is white and any others grey. A block taller than the panel
    starts at the top. Raises KeyError for a size other than "small" or "large".
    """
    total = sum(_HEIGHT[size] for _text, size in lines) + _GAP * (len(lines) - 1)
    y = max(0, (MATRIX_HEIGHT - total) // 2)
    rows = []
    for index, (text, size) in enumerate(lines):
        color = FIRST_COLOR if index == 0 else OTHER_COLOR
        rows.append(Text(x=centered_x(text, size, MATRIX_WIDTH), y=y, text=text, color=color, size=size))
        y += _HEIGHT[size] + _GAP
    return rows


def status_row(text):
    """The Text command for one small row of `text` on the panel's bottom edge, centred and grey.

    Drawn with a message such as the splash and not as part of its centred block, so adding it does not move the
    rows above it. Text wider than the panel starts at the left edge.
    """
    return Text(
        x=centered_x(text, "small", MATRIX_WIDTH),
        y=MATRIX_HEIGHT - _HEIGHT["small"],
        text=text,
        color=OTHER_COLOR,
        size="small",
    )
