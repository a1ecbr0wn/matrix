"""Shared display-region geometry for the 64x32 panel.

Single source of truth for the layout both compositors (simulator and
hardware) and the apps position against:

    y=0                          y=15   y=16                          y=31
    +--------------+--------------+     +------------------------------+
    | CLOCK BOX    | ICON AREA    |     | BOTTOM STRIP (2 rows, full   |
    | x:0-31       | x:32-63      |     | width) x:0-63                |
    +--------------+--------------+     +------------------------------+

The clock box holds the always-on local clock. The icon area holds the
current cycling app's static info (an Icon or short Text label, in the
area's own local 0-31 x space — the compositor offsets it by ICON_AREA_X).
The bottom strip holds the app's up-to-two text rows, in absolute panel
coordinates (never offset by the compositor). A Grid command may also sit in
the rows, anywhere on the panel. A frame marked fullscreen takes over the whole
panel: the compositor then draws neither the clock box nor the icon area.
"""

MATRIX_WIDTH = 64
MATRIX_HEIGHT = 32

CLOCK_BOX_X = 0
CLOCK_BOX_Y = 0
CLOCK_BOX_WIDTH = MATRIX_WIDTH // 2
CLOCK_BOX_HEIGHT = MATRIX_HEIGHT // 2

ICON_AREA_X = MATRIX_WIDTH // 2
ICON_AREA_Y = 0
ICON_AREA_WIDTH = MATRIX_WIDTH // 2
ICON_AREA_HEIGHT = MATRIX_HEIGHT // 2

BOTTOM_X = 0
BOTTOM_Y = MATRIX_HEIGHT // 2
BOTTOM_WIDTH = MATRIX_WIDTH
BOTTOM_HEIGHT = MATRIX_HEIGHT // 2

# Two large-font (7px) rows with a 1px gap tile the 16px bottom strip,
# leaving a 1px margin at the panel's bottom edge.
ROW1_Y = BOTTOM_Y
ROW2_Y = BOTTOM_Y + 8
