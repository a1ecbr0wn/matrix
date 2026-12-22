from .draw_commands import Icon
from .layout import ICON_AREA_HEIGHT, ICON_AREA_WIDTH

# Dot-matrix icon glyphs (rows top-to-bottom, '1' = lit pixel). Sizes vary
# per icon (9-15 wide) — icons never render simultaneously, so there's no
# need for a single shared canvas size. Covers the weather conditions
# WeatherApp.CONDITION_ICONS maps to, plus the per-app marks shown in the
# top-right icon area (bus, train, tube_roundel, football — see core.layout).
# Used by the simulator to draw icons as actual LED dots, matching the
# pixel_font approach for text (see Matrix Specification.md §12 — the
# simulator is visually representative, not pixel-identical to the hardware).
# The hardware renderer (hardware/renderer.py) draws the same data as cached
# displayio TileGrids, built from icon_layer_rows and icon_palette_colors.
ICON_WIDTH = 9
ICON_HEIGHT = 9


def _pad(rows, n=1):
    return [("0" * n) + row + ("0" * n) for row in rows]


def _row(width, *spans):
    """Build a row string of `width` from (start, end) lit-pixel spans — safer
    than hand-typing/counting long binary strings."""
    chars = ["0"] * width
    for start, end in spans:
        for i in range(start, end):
            chars[i] = "1"
    return "".join(chars)


CLOUD_WIDTH = 15

# Wider-than-tall, two offset lobes (smaller/lower on the left, bigger/higher
# on the right — like most real cloud icon sets, BBC weather included)
# merging into a flat-bottomed body, rather than one tall central dome (which
# read as a mushroom cap on a stem). Sized up from the original 13x6 pass —
# bigger lobes, an extra full-width body row.
_CLOUD_TOP = [
    _row(CLOUD_WIDTH, (9, 13)),
    _row(CLOUD_WIDTH, (2, 5), (8, 14)),
    _row(CLOUD_WIDTH, (1, 14)),
    _row(CLOUD_WIDTH, (0, 15)),
    _row(CLOUD_WIDTH, (0, 15)),
    _row(CLOUD_WIDTH, (0, 15)),
    _row(CLOUD_WIDTH, (1, 14)),
]

# Precipitation rows designed at 11-wide, then padded 2px each side to center
# under the 15-wide cloud above.
_RAIN_ROWS = _pad(["01001001001", "00100100100", "00000000000", "01001001001"], n=2)
_SNOW_ROWS = _pad(["01000100010", "11101110111", "01000100010", "00000000000"], n=2)
_BOLT_ROWS = _pad(["00000110000", "00011111100", "00001100000", "00011000000"], n=2)

# Side-view London double-decker facing right: flat roof, upper-deck window
# band (gaps = windows), a solid band between decks, a lower deck whose wide
# front gap (cols 10-12) is the cab windscreen, skirt, and two wheels below
# the body. Drawn red by BusApp.
_BUS_ROWS = [
    _row(14, (1, 13)),
    _row(14, (0, 2), (4, 6), (8, 10), (12, 14)),
    _row(14, (0, 2), (4, 6), (8, 10), (12, 14)),
    _row(14, (0, 14)),
    _row(14, (0, 2), (4, 6), (8, 10), (13, 14)),
    _row(14, (0, 2), (4, 6), (8, 10), (13, 14)),
    _row(14, (0, 14)),
    _row(14, (2, 4), (10, 12)),
]

# Side-view train: two carriages (cols 0-6 and 8-14) with a coupling gap
# between, window pillars, and two wheels under each carriage.
_TRAIN_ROWS = [
    _row(15, (0, 7), (8, 15)),
    _row(15, (0, 1), (3, 4), (6, 7), (8, 9), (11, 12), (14, 15)),
    _row(15, (0, 1), (3, 4), (6, 7), (8, 9), (11, 12), (14, 15)),
    _row(15, (0, 7), (8, 15)),
    _row(15, (0, 7), (8, 15)),
    _row(15, (1, 3), (4, 6), (9, 11), (12, 14)),
]

# TfL roundel: ring on layer '1', bar on layer '2', crossing the full canvas
# width, wider than the ring — the classic proportions. Its fixed brand
# colours live in ICON_PALETTES below.
_ROUNDEL_ROWS = [
    _row(15, (5, 10)),
    _row(15, (3, 5), (10, 12)),
    _row(15, (2, 3), (12, 13)),
    _row(15, (2, 3), (12, 13)),
    "2" * 15,
    "2" * 15,
    "2" * 15,
    _row(15, (2, 3), (12, 13)),
    _row(15, (2, 3), (12, 13)),
    _row(15, (3, 5), (10, 12)),
    _row(15, (5, 10)),
]

# Closed ring with a centre patch suggesting the classic panel pattern.
_FOOTBALL_ROWS = [
    _row(9, (2, 7)),
    _row(9, (1, 2), (7, 8)),
    _row(9, (0, 1), (8, 9)),
    _row(9, (0, 1), (3, 6), (8, 9)),
    _row(9, (0, 1), (3, 6), (8, 9)),
    _row(9, (0, 1), (3, 6), (8, 9)),
    _row(9, (0, 1), (8, 9)),
    _row(9, (1, 2), (7, 8)),
    _row(9, (2, 7)),
]

# The GitHub mark: a one-pixel ring round a solid, eyeless cat with a tail curling left, with a dark gap
# between them. Drawn near-white by GithubGridApp.
_GITHUB_ROWS = [
    row.replace("#", "1").replace(".", "0")
    for row in (
        "....#######....",
        "..##.......##..",
        ".#..#.....#..#.",
        "#...##...##...#",
        "#...#######...#",
        "#..#########..#",
        "#..#########..#",
        "#..#########..#",
        "#..#########..#",
        "#...#######...#",
        "#.#...###.....#",
        "#..##.###.....#",
        ".#...#####...#.",
        "..##..###..##..",
        "....#######....",
    )
]

# A page of a wall calendar: two binder rings (layer 1, the app's tint) over a header band (layer 2, red), then a
# frame whose body is a grid of day dots (layer 1, the app's tint).
_CALENDAR_ROWS = [
    "00100000100",
    "22222222222",
    "22222222222",
    "11111111111",
    "10000000001",
    "10101010101",
    "10000000001",
    "10101010101",
    "10000000001",
    "10101010101",
    "11111111111",
]

# An analogue clock face showing 3 o'clock: a ring, the minute hand up and the hour hand right.
_CLOCK_ROWS = [
    "00011111000",
    "00100000100",
    "01000100010",
    "10000100001",
    "10000100001",
    "10000111001",
    "10000000001",
    "10000000001",
    "01000000010",
    "00100000100",
    "00011111000",
]

# A price chart: the two axes (layer 1, grey) and a jagged line rising to the top right (layer 2, green). It is the
# icon of the stock_list app, which lists several symbols and so has no one ticker to show.
_CHART_ROWS = [
    "100000000000000",
    "100000000000002",
    "100000000000020",
    "100000000000200",
    "100000000202000",
    "100000002020000",
    "100000020000000",
    "100020200000000",
    "100202000000000",
    "102000000000000",
    "100000000000000",
    "100000000000000",
    "111111111111111",
]

# The same chart at 11 by 9, for when the rows beside it are cramped (stock_list showing three symbols).
_CHART_SMALL_ROWS = [
    "10000000002",
    "10000000020",
    "10000000200",
    "10000020000",
    "10000202000",
    "10020000000",
    "10202000000",
    "10000000000",
    "11111111111",
]

# The blocky Claude Code creature: two eyes, an arm at each side and four legs.
_CLAUDE_ROWS = [
    "00111111111111100",
    "00111111111111100",
    "00110111111101100",
    "00110111111101100",
    "11111111111111111",
    "11111111111111111",
    "00111111111111100",
    "00111111111111100",
    "00010100000101000",
    "00010100000101000",
]

ICONS = {
    "bus": _BUS_ROWS,
    "calendar": _CALENDAR_ROWS,
    "chart": _CHART_ROWS,
    "chart_small": _CHART_SMALL_ROWS,
    "claude": _CLAUDE_ROWS,
    "clock": _CLOCK_ROWS,
    "train": _TRAIN_ROWS,
    "tfl_roundel": _ROUNDEL_ROWS,
    "football": _FOOTBALL_ROWS,
    "github": _GITHUB_ROWS,
    "sun": [
        "000010000",
        "001000100",
        "000111000",
        "001111100",
        "101111101",
        "001111100",
        "000111000",
        "001000100",
        "000010000",
    ],
    "cloud": _CLOUD_TOP + [_row(CLOUD_WIDTH)] * 4,
    "cloud_rain": _CLOUD_TOP + _RAIN_ROWS,
    "cloud_snow": _CLOUD_TOP + _SNOW_ROWS,
    "thunderstorm": _CLOUD_TOP + _BOLT_ROWS,
    "fog": [
        "000000000",
        "111111111",
        "000000000",
        "111111111",
        "000000000",
        "111111111",
        "000000000",
        "111111111",
        "000000000",
    ],
}


# Fixed colours for multi-colour icons, keyed by icon name then glyph layer
# digit. Glyph rows may use '1'-'9' as layer digits; any layer an icon's
# palette doesn't map falls back to the Icon command's tint colour, so
# single-colour icons (the majority) need no entry here at all.
ICON_PALETTES = {
    "tfl_roundel": {"1": "#dc241f", "2": "#0019a8"},
    "calendar": {"2": "#dc241f"},
    "chart": {"1": "#a0a0a0", "2": "#00ff4a"},
    "chart_small": {"1": "#a0a0a0", "2": "#00ff4a"},
}


def icon_pixels(name, layer="1"):
    """Yield (col, row) for each pixel of the named icon lit on `layer` (a
    glyph digit '1'-'9', see ICON_PALETTES); blank if unknown."""
    rows = ICONS.get(name, ICONS["cloud"])
    for row, bits in enumerate(rows):
        for col, bit in enumerate(bits):
            if bit == layer:
                yield col, row


def icon_layer_colors(name, tint):
    """{layer digit: hex colour} for every layer the named icon uses — the
    icon's own palette colour where defined, the caller's tint otherwise."""
    rows = ICONS.get(name, ICONS["cloud"])
    palette = ICON_PALETTES.get(name, {})
    layers = {bit for bits in rows for bit in bits if bit != "0"}
    return {layer: palette.get(layer, tint) for layer in sorted(layers)}


def icon_layer_rows(name):
    """Return the named icon as rows of ints: 0 for an unlit pixel, else its layer digit.

    Falls back to the cloud icon if the name is unknown. The hardware renderer copies these
    values into a displayio.Bitmap, so lit pixels match those yielded by icon_pixels.
    """
    return [[int(bit) for bit in bits] for bits in ICONS.get(name, ICONS["cloud"])]


def icon_palette_colors(name, tint):
    """Return the hex colour for each layer of the named icon, indexed by layer number.

    The list runs from 0 to the icon's highest layer. Entry 0 and any layer the icon does not
    use are None; the used layers take their colour from icon_layer_colors, which falls back
    to tint. The hardware renderer builds a displayio.Palette from this, with None entries
    made transparent.
    """
    colors = icon_layer_colors(name, tint)
    highest = 0
    for layer in colors:
        highest = max(highest, int(layer))
    return [colors.get(str(layer)) for layer in range(highest + 1)]


def icon_size(name):
    """(width, height) of the named icon's canvas (cloud fallback if unknown)."""
    rows = ICONS.get(name, ICONS["cloud"])
    return max(len(bits) for bits in rows), len(rows)


def centered_icon(name, color):
    """Icon draw command centered in the top-right icon area (see core.layout) —
    the convention every app's logo follows."""
    width, height = icon_size(name)
    return Icon(
        x=max(0, (ICON_AREA_WIDTH - width) // 2),
        y=max(0, (ICON_AREA_HEIGHT - height) // 2),
        name=name,
        color=color,
    )
