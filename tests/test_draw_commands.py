from matrix_apps.core.draw_commands import AppFrame, EMPTY_FRAME, Grid, Icon, Text
from matrix_apps.core.pixel_icons import ICONS, icon_palette_colors, icon_pixels

TEXT = Text(x=0, y=16, text="HI", color="#ffffff", size="small")


def _grid_lit_pixels(grid, layer):
    return {(col, row) for row, bits in enumerate(grid.rows) for col, bit in enumerate(bits) if bit == layer}


def test_grid_carries_a_position_rows_of_layer_digits_and_colours():
    grid = Grid(x=3, y=17, rows=["012", "210"], colors=[None, "#102030", "#405060"])
    assert (grid.x, grid.y) == (3, 17)
    assert grid.rows == ["012", "210"]
    assert grid.colors == [None, "#102030", "#405060"]


def test_a_grid_built_from_an_icons_data_lights_the_icons_pixels():
    # A Grid takes the same data an icon does, so an icon drawn as a Grid has the icon's own lit pixels.
    for name in ("tfl_roundel", "bus", "sun"):
        grid = Grid(x=0, y=0, rows=ICONS[name], colors=icon_palette_colors(name, "#e6edf3"))
        for layer in {bit for bits in ICONS[name] for bit in bits} - {"0"}:
            assert _grid_lit_pixels(grid, layer) == set(icon_pixels(name, layer))


def test_a_frame_is_not_full_screen_unless_the_app_says_so():
    assert AppFrame(icon=None, rows=[TEXT]).fullscreen is False
    assert AppFrame(None, [TEXT]).fullscreen is False
    assert EMPTY_FRAME.fullscreen is False


def test_a_frame_can_be_marked_full_screen():
    frame = AppFrame(icon=None, rows=[TEXT], fullscreen=True)
    assert frame.fullscreen is True
    assert frame.icon is None
    assert frame.rows == [TEXT]


def test_frames_with_the_same_fields_are_equal():
    icon = Icon(x=0, y=0, name="sun", color="#ffffff")
    assert AppFrame(icon=icon, rows=[TEXT]) == AppFrame(icon=icon, rows=[TEXT])
    assert AppFrame(icon=icon, rows=[TEXT]) != AppFrame(icon=icon, rows=[TEXT], fullscreen=True)


def test_rows_can_hold_text_and_a_grid_together():
    grid = Grid(x=0, y=17, rows=["11"], colors=[None, "#0e6b2a"])
    frame = AppFrame(icon=None, rows=[TEXT, grid])
    assert frame.rows == [TEXT, grid]
