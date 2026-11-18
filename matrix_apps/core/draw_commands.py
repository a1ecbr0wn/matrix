from collections import namedtuple

# size: "small" (3x5 font) or "large" (5x7 font), per Matrix Visual Design.md typography.
Text = namedtuple("Text", ["x", "y", "text", "color", "size"])

# name: e.g. "sun", "cloud", "cloud_rain" — pixel icon glyphs. `color` tints
# any glyph layer the icon's own palette doesn't cover; multi-colour logos
# (e.g. the TfL roundel) carry their fixed colours in core.pixel_icons's
# ICON_PALETTES instead of here.
Icon = namedtuple("Icon", ["x", "y", "name", "color"])

# A block of pixels drawn from rows of layer digits, in absolute panel coordinates (the compositor does
# not offset it). `rows` is a list of equal-length strings where "0" is not drawn and "1"-"9" is a layer;
# `colors` is a list indexed by layer holding a "#rrggbb" colour or None. It is the same data an icon is
# built from (core.pixel_icons's icon_layer_rows and icon_palette_colors), for apps whose picture is
# computed from their data, such as the GitHub contributions grid.
Grid = namedtuple("Grid", ["x", "y", "rows", "colors"])

_AppFrame = namedtuple("AppFrame", ["icon", "rows", "fullscreen"])


def AppFrame(icon, rows, fullscreen=False):
    """One cycling app's frame.

    `icon` is a single Icon or Text (app's choice) placed in the top-right icon area, in that area's own
    local coordinate space (the compositor offsets it by core.layout.ICON_AREA_X), or None.
    `rows` is a list of Text and Grid commands placed in absolute panel coordinates (the compositor does
    not offset them): normally 0-2 Text rows in the shared full-width bottom strip (y = core.layout's
    ROW1_Y / ROW2_Y), but a Grid may sit anywhere.
    `fullscreen` is True for a frame that takes over the whole panel: the compositor then draws neither the
    local clock nor the icon. It is False unless an app sets it.

    This is a function rather than a namedtuple class with a default because CircuitPython's namedtuple
    has no `defaults`; it returns a plain namedtuple, so frames compare equal field by field.
    """
    return _AppFrame(icon, rows, fullscreen)


EMPTY_FRAME = AppFrame(icon=None, rows=[])

# Per-character advance (glyph width + 1px gap) for each Text size, in real
# matrix pixels. Apps that need to scroll a Text command (see core.scroll)
# use this to estimate the string's on-screen width without depending on the
# hardware's actual BDF font metrics.
CHAR_ADVANCE = {"small": 4, "large": 6}


def text_pixel_width(text, size):
    return len(text) * CHAR_ADVANCE[size]


def centered_x(text, size, viewport_width):
    """x that centers `text` within `viewport_width` (0 if it doesn't fit).
    Bottom-strip rows are centered by convention — text wider than the strip
    scrolls as a marquee instead (see core.marquee / core.scroll)."""
    return max(0, (viewport_width - text_pixel_width(text, size)) // 2)
