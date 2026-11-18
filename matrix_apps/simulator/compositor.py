import pygame

from ..core.draw_commands import Text, Icon, Grid
from ..core.layout import MATRIX_WIDTH, MATRIX_HEIGHT, ICON_AREA_X
from ..core.pixel_font import glyph_advance, glyph_pixels
from ..core.pixel_icons import icon_pixels, icon_layer_colors

DOT_ROW_HEIGHT = 6
DOT_SPACING = 4

PANEL_BG = (8, 8, 8)
LED_OFF = (28, 28, 28)


def _color(hex_color):
    h = hex_color.lstrip("#")
    return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))


class SimulatorCompositor:
    """Draws the same Text/Icon command lists the hardware compositor consumes
    as individual round LED dots over a dim unlit-pixel grid — visually
    representative of a real dot-matrix panel. Text uses the hardware's own
    BDF fonts (fonts/*.bdf, see core.pixel_font), so letter shapes and
    spacing match; the board's label placement does not come from here
    (see Matrix Specification.md §12)."""

    def __init__(self, scale=10):
        self.scale = scale
        width = MATRIX_WIDTH * scale
        height = (MATRIX_HEIGHT + DOT_ROW_HEIGHT) * scale
        self.screen = pygame.display.set_mode((width, height))
        pygame.display.set_caption("Matrix Display Simulator")
        self._dot_radius = max(1, round(scale * 0.42))

    def draw_frame(self, local_commands, current_frame, dot_count, active_dot_index):
        """local_commands: the local clock's flat Text list (clock box, no offset).
        current_frame: the active cycling app's AppFrame — its icon is offset
        into the top-right icon area, its rows are drawn at their absolute
        positions (Text in the full-width bottom strip, a Grid anywhere; see
        core.layout). A frame marked fullscreen is drawn without the local clock
        and without its icon."""
        self.screen.fill(PANEL_BG)
        self._draw_led_grid()
        if not current_frame.fullscreen:
            self._draw_commands(local_commands, offset_x=0)
            if current_frame.icon is not None:
                self._draw_commands([current_frame.icon], offset_x=ICON_AREA_X)
        self._draw_commands(current_frame.rows, offset_x=0)
        self._draw_dots(dot_count, active_dot_index)
        pygame.display.flip()

    def dot_index_at(self, pos):
        """Map a mouse click position to a dot index, or None if outside the dot row."""
        x, y = pos
        dot_row_y = MATRIX_HEIGHT * self.scale
        if y < dot_row_y:
            return None
        return (x // self.scale) // DOT_SPACING

    def _draw_led_grid(self):
        for row in range(MATRIX_HEIGHT):
            for col in range(MATRIX_WIDTH):
                center = (col * self.scale + self.scale // 2, row * self.scale + self.scale // 2)
                pygame.draw.circle(self.screen, LED_OFF, center, self._dot_radius)

    def _draw_commands(self, commands, offset_x):
        for command in commands:
            if isinstance(command, Text):
                self._draw_text(command, offset_x)
            elif isinstance(command, Icon):
                self._draw_icon(command, offset_x)
            elif isinstance(command, Grid):
                self._draw_grid(command, offset_x)

    def _draw_grid(self, command, offset_x):
        """Draw a Grid command as one LED dot per lit pixel, shifted by offset_x.

        Layer "0" is not drawn, so command.colors[0] is never read; every other layer uses its entry in
        command.colors.
        """
        radius = max(1, round(self.scale * 0.48))
        for row, bits in enumerate(command.rows):
            for col, bit in enumerate(bits):
                if bit == "0":
                    continue
                center = (
                    round((offset_x + command.x + col) * self.scale + self.scale / 2),
                    round((command.y + row) * self.scale + self.scale / 2),
                )
                pygame.draw.circle(self.screen, _color(command.colors[int(bit)]), center, radius)

    def _draw_text(self, command, offset_x):
        color = _color(command.color)
        # cell == self.scale always: every lit pixel — large or small font —
        # sits on the same integer LED grid as the background dots. A real
        # panel has no sub-pixel LED positions, so "small" text uses its own
        # native-size 3x5 glyphs (fonts/3x5.bdf via core.pixel_font) rather than
        # a fractionally-scaled render of the 5x7 font (fonts/5x7.bdf). Character
        # spacing is each font's DWIDTH.
        cell = self.scale
        radius = max(1, round(cell * 0.48))
        char_advance = glyph_advance(command.size)
        origin_x = (offset_x + command.x) * self.scale
        origin_y = command.y * self.scale
        for index, char in enumerate(command.text):
            char_x = origin_x + index * char_advance * cell
            for col, row in glyph_pixels(char, command.size):
                center = (
                    round(char_x + col * cell + cell / 2),
                    round(origin_y + row * cell + cell / 2),
                )
                pygame.draw.circle(self.screen, color, center, radius)

    def _draw_icon(self, command, offset_x):
        origin_x = (offset_x + command.x) * self.scale
        origin_y = command.y * self.scale
        radius = max(1, round(self.scale * 0.48))
        for layer, hex_color in icon_layer_colors(command.name, command.color).items():
            color = _color(hex_color)
            for col, row in icon_pixels(command.name, layer):
                center = (
                    round(origin_x + col * self.scale + self.scale / 2),
                    round(origin_y + row * self.scale + self.scale / 2),
                )
                pygame.draw.circle(self.screen, color, center, radius)

    def _draw_dots(self, count, active_index):
        y = MATRIX_HEIGHT * self.scale + self.scale
        for index in range(count):
            x = index * DOT_SPACING * self.scale + self.scale
            color = (60, 255, 90) if index == active_index else (60, 60, 60)
            pygame.draw.circle(self.screen, color, (x, y), max(2, self.scale // 3))
