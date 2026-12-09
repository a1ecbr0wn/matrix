"""Tests for the simulator's compositor, which needs pygame (skipped where it is not installed)."""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pytest

pygame = pytest.importorskip("pygame")

from matrix_apps.core.draw_commands import AppFrame, Grid, Icon, Text
from matrix_apps.core.pixel_icons import icon_pixels
from matrix_apps.simulator.compositor import LED_OFF, SimulatorCompositor
from matrix_apps.simulator.pixel_font import glyph_pixels

SCALE = 4
CLOCK = Text(x=0, y=0, text="A", color="#ff0000", size="large")
ROW = Text(x=0, y=16, text="A", color="#00ff00", size="large")
ICON = Icon(x=2, y=2, name="sun", color="#0000ff")
GRID = Grid(x=5, y=17, rows=["12", "20"], colors=[None, "#102030", "#405060"])


@pytest.fixture
def compositor():
    yield SimulatorCompositor(scale=SCALE)
    pygame.display.quit()


def _pixel(compositor, col, row):
    """The colour at the centre of the LED at (col, row)."""
    return tuple(compositor.screen.get_at((col * SCALE + SCALE // 2, row * SCALE + SCALE // 2)))[:3]


def _lit(text):
    col, row = next(iter(glyph_pixels(text.text[0], text.size)))
    return text.x + col, text.y + row


def _draw(compositor, frame):
    compositor.draw_frame([CLOCK], frame, dot_count=1, active_dot_index=0)


def test_a_normal_frame_draws_the_clock_icon_and_rows(compositor):
    _draw(compositor, AppFrame(icon=ICON, rows=[ROW]))
    assert _pixel(compositor, *_lit(CLOCK)) == (255, 0, 0)
    assert _pixel(compositor, *_lit(ROW)) == (0, 255, 0)
    col, row = next(iter(icon_pixels("sun")))
    assert _pixel(compositor, 32 + ICON.x + col, ICON.y + row) == (0, 0, 255)


def test_a_full_screen_frame_draws_neither_the_clock_nor_the_icon(compositor):
    _draw(compositor, AppFrame(icon=ICON, rows=[ROW], fullscreen=True))
    assert _pixel(compositor, *_lit(CLOCK)) == LED_OFF[:3]
    col, row = next(iter(icon_pixels("sun")))
    assert _pixel(compositor, 32 + ICON.x + col, ICON.y + row) == LED_OFF[:3]
    assert _pixel(compositor, *_lit(ROW)) == (0, 255, 0)


def test_a_grid_draws_each_lit_cell_in_its_colour(compositor):
    _draw(compositor, AppFrame(icon=None, rows=[GRID]))
    assert _pixel(compositor, 5, 17) == (0x10, 0x20, 0x30)
    assert _pixel(compositor, 6, 17) == (0x40, 0x50, 0x60)
    assert _pixel(compositor, 5, 18) == (0x40, 0x50, 0x60)


def test_a_grid_leaves_layer_zero_cells_unlit(compositor):
    _draw(compositor, AppFrame(icon=None, rows=[GRID]))
    assert _pixel(compositor, 6, 18) == LED_OFF[:3]


def test_a_grid_in_a_full_screen_frame_is_drawn(compositor):
    _draw(compositor, AppFrame(icon=None, rows=[GRID], fullscreen=True))
    assert _pixel(compositor, 5, 17) == (0x10, 0x20, 0x30)
