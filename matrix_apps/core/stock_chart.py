"""The day's graph for a Quote, as the layer rows of a Grid (see core.draw_commands).

No board imports. Layer 1 is the line of closes, layer 2 is the previous close as a dotted baseline and layer 3 is the
area under the line, in a dimmer shade of the line's colour; layer 0 is not drawn. The x axis is the session the
points belong to, so a half-finished day fills the left half and grows. The y axis spans the day's lowest and highest
close and the previous close, so the baseline is always inside the graph.
"""

from .stock_quote import DOWN, FLAT, UP

# Green is the brightest level of the GitHub grid's ramp; the red matches it in brightness. The panel is driven at
# 6 bits a channel, so the baseline is dim but not dark.
UP_COLOR = "#00ff4a"
DOWN_COLOR = "#ff2a2a"
FLAT_COLOR = "#a0a0a0"
BASELINE = "#404040"
# The area under the line: each line colour at a quarter of its brightness, so the line stands out from it.
UP_FILL = "#004012"
DOWN_FILL = "#400a0a"
FLAT_FILL = "#282828"

_COLORS = {UP: UP_COLOR, DOWN: DOWN_COLOR, FLAT: FLAT_COLOR}
_FILLS = {UP: UP_FILL, DOWN: DOWN_FILL, FLAT: FLAT_FILL}


def chart_colors(direction):
    """The `colors` list for the Grid, indexed by layer: nothing, the line in the direction's colour, the baseline, and
    the fill under the line in a dimmer shade of the same colour."""
    return [None, _COLORS[direction], BASELINE, _FILLS[direction]]


def chart_direction(quote):
    """UP when the last close is at or above the previous close, DOWN when below, so the line is never grey.

    A quote with no points is judged by its price.
    """
    last = quote.points[-1][1] if quote.points else quote.price
    return UP if last >= quote.previous_close else DOWN


def _fill(grid, x, y0, y1):
    """Set layer 1 in column x from row y0 to row y1, in either order."""
    for y in range(min(y0, y1), max(y0, y1) + 1):
        grid[y][x] = "1"


def chart_rows(quote, width, height):
    """`height` strings of `width` layer digits drawing the quote's day.

    A time outside the session is drawn at the nearest edge. The line joins each point to the next with a pixel in
    every column between, and a step steeper than one row a column is a vertical run, so it has no gap. Under the
    line, in every column it reaches, the rows below its lowest pixel are filled (layer 3), except where the baseline
    has a dot, which stays visible. A flat day is a line across the middle row. With no points only the baseline is
    drawn.
    """
    start, end = quote.session
    closes = [close for _when, close in quote.points]
    low = min(closes + [quote.previous_close])
    high = max(closes + [quote.previous_close])

    def column(when):
        if end <= start:
            return 0
        return min(width - 1, max(0, round((when - start) / (end - start) * (width - 1))))

    def row(price):
        if high == low:
            return height // 2
        return (height - 1) - round((price - low) / (high - low) * (height - 1))

    grid = [["0"] * width for _ in range(height)]
    baseline = row(quote.previous_close)
    for x in range(0, width, 2):
        grid[baseline][x] = "2"

    pixels = [(column(when), row(close)) for when, close in quote.points]
    if pixels:
        x0, y0 = pixels[0]
        grid[y0][x0] = "1"
        for x1, y1 in pixels[1:]:
            if x1 == x0:
                _fill(grid, x1, y0, y1)
            else:
                previous = y0
                for x in range(x0 + 1, x1 + 1):
                    current = y0 + round((y1 - y0) * (x - x0) / (x1 - x0))
                    _fill(grid, x, previous, current)
                    previous = current
            x0, y0 = x1, y1
        # Fill under the line, a column at a time from its lowest pixel down. The baseline's dots are kept.
        for x in range(width):
            lowest = -1
            for y in range(height):
                if grid[y][x] == "1":
                    lowest = y
            if lowest >= 0:
                for y in range(lowest + 1, height):
                    if grid[y][x] == "0":
                        grid[y][x] = "3"
    return ["".join(line) for line in grid]
