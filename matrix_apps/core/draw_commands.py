from collections import namedtuple

# size: "small" (3x5 font) or "large" (5x7 font), per Matrix Visual Design.md typography.
Text = namedtuple("Text", ["x", "y", "text", "color", "size"])

# name: e.g. "sun", "cloud", "cloud_rain" — pixel icon glyphs.
Icon = namedtuple("Icon", ["x", "y", "name", "color"])
