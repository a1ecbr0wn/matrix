from collections import namedtuple

# size: "small" (3x5 font) or "large" (5x7 font), per Matrix Visual Design.md typography.
Text = namedtuple("Text", ["x", "y", "text", "color", "size"])

# name: e.g. "sun", "cloud", "cloud_rain" — pixel icon glyphs. `color` tints
# any glyph layer the icon's own palette doesn't cover; multi-colour logos
# (e.g. the TfL roundel) carry their fixed colours in core.pixel_icons's
# ICON_PALETTES instead of here.
Icon = namedtuple("Icon", ["x", "y", "name", "color"])

# One cycling app's frame. `icon` is a single Icon or Text (app's choice)
# placed in the top-right icon area, in that area's own local coordinate
# space (the compositor offsets it by core.layout.ICON_AREA_X), or None.
# `rows` is a list of 0-2 Text commands placed in the shared full-width
# bottom strip, already in absolute panel coordinates (y = core.layout's
# ROW1_Y / ROW2_Y) — the compositor does not offset them.
AppFrame = namedtuple("AppFrame", ["icon", "rows"])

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
