"""The price and change as text, and where the two stock apps put their rows on the panel.

No board imports. Rows are draw commands (see core.draw_commands) in absolute panel coordinates: chart_header takes
the icon area's x as offset_x, and list_texts works from the bottom strip or the whole panel.
"""

from .draw_commands import CHAR_ADVANCE, Text, centered_x
from .layout import BOTTOM_Y, ICON_AREA_WIDTH, MATRIX_HEIGHT, MATRIX_WIDTH, ROW1_Y
from .stock_chart import DOWN_COLOR, FLAT_COLOR, UP_COLOR
from .stock_quote import DOWN, UP, change_percent

TICKER_COLOR = "#ffffff"
# Shown where a value is missing or too wide to show.
NO_VALUE = "--"

# The pitch of the list's rows: large rows leave 1 pixel between them (7 high) and small rows none (5 high), which is
# all that three of them fit in the bottom half.
_PITCH = {"large": 8, "small": 5}
_CHART_TICKER_Y = 1
_CHART_SECOND_Y = 9
_CHART_LARGE_TICKER_CHARS = 5
_CHART_SMALL_TICKER_CHARS = 8
# The blank pixels kept between a ticker and its change, and the margin at each side of the panel.
_ROW_GAP = 2
_MARGIN = 1

_COLORS = {UP: UP_COLOR, DOWN: DOWN_COLOR}

# The fewest and most symbols a stock_list mode shows.
COUNTS = {"strip": (2, 3), "full": (2, 4)}


def direction_color(direction_name):
    """The colour of a direction (see core.stock_quote): green up, red down, grey flat."""
    return _COLORS.get(direction_name, FLAT_COLOR)


def price_text(quote, max_pixels=ICON_AREA_WIDTH):
    """The price with the decimals Yahoo quotes it with, rounded to whole units when that is wider than `max_pixels`
    in the small font, and NO_VALUE when even that is too wide, since cutting a number would show the wrong one."""
    text = ("%%.%df" % quote.decimals) % quote.price
    if len(text) * CHAR_ADVANCE["small"] - 1 > max_pixels:
        text = "%.0f" % quote.price
    if len(text) * CHAR_ADVANCE["small"] - 1 > max_pixels:
        return NO_VALUE
    return text


def change_text(quote, decimals):
    """The change on the day as a signed percentage with `decimals` decimals, such as +2.05%.

    A change that shows as zero has no sign, so there is never a -0.00%.
    """
    shown = round(change_percent(quote), decimals)
    if shown == 0:
        sign = ""
    else:
        sign = "+" if shown > 0 else "-"
    return ("%s%%.%df%%%%" % (sign, decimals)) % abs(shown)


def chart_header(label, second_line, color, offset_x=0):
    """The two Text lines of the stock_chart icon area, shifted right by `offset_x` (the area's x on the panel).

    The ticker is white and centred, large when it is at most five characters and small, cut at eight, when longer.
    Beneath it is `second_line` (the price or the change) in the small font and `color`.
    """
    if len(label) <= _CHART_LARGE_TICKER_CHARS:
        size, text = "large", label
    else:
        size, text = "small", label[:_CHART_SMALL_TICKER_CHARS]
    ticker = Text(
        x=offset_x + centered_x(text, size, ICON_AREA_WIDTH),
        y=_CHART_TICKER_Y,
        text=text,
        color=TICKER_COLOR,
        size=size,
    )
    second = Text(
        x=offset_x + centered_x(second_line, "small", ICON_AREA_WIDTH),
        y=_CHART_SECOND_Y,
        text=second_line,
        color=color,
        size="small",
    )
    return [ticker, second]


def _layout(mode, count):
    """(size, y of the first row) for `count` rows in `mode`, or ValueError for a count or mode that has no layout."""
    if mode == "strip":
        if count == 2:
            return "large", ROW1_Y
        if count == 3:
            return "small", BOTTOM_Y
    elif mode == "full":
        if 2 <= count <= 4:
            size = "large"
            return size, (MATRIX_HEIGHT - (count * _PITCH[size] - 1)) // 2
    else:
        raise ValueError("Unknown stock_list mode: %r" % (mode,))
    raise ValueError(
        "stock_list %s mode shows %s symbols, not %d" % (mode, "2 or 3" if mode == "strip" else "2 to 4", count)
    )


def list_texts(rows, mode):
    """The Text commands for a list: for each (label, value, color) in `rows`, the label on the left and the value on
    the right, both in `color`, in absolute panel coordinates.

    "strip" is two rows in the large font or three in the small font in the bottom half; "full" is two to four large
    rows centred top to bottom. A label is cut so that it ends at least two pixels before its value, whatever the
    value's width, and keeps at least one character. Raises ValueError for a mode or a number of rows with no layout.
    """
    size, y = _layout(mode, len(rows))
    advance = CHAR_ADVANCE[size]
    texts = []
    for label, value, color in rows:
        value_x = MATRIX_WIDTH - len(value) * advance
        room = max(1, (value_x - _MARGIN - _ROW_GAP + 1) // advance)
        texts.append(Text(x=_MARGIN, y=y, text=label[:room], color=color, size=size))
        texts.append(Text(x=value_x, y=y, text=value, color=color, size=size))
        y += _PITCH[size]
    return texts
