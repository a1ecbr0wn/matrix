import pygame

from ..core.draw_commands import Text, Icon

MATRIX_WIDTH = 64
MATRIX_HEIGHT = 32
DOT_ROW_HEIGHT = 6
DOT_SPACING = 4


def _color(hex_color):
    h = hex_color.lstrip("#")
    return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))


class SimulatorCompositor:
    """Draws the same Text/Icon command lists the hardware compositor consumes,
    into a pygame window — visually representative, not pixel-identical to the
    hardware's BDF font (see Matrix Specification.md §12)."""

    def __init__(self, scale=10):
        self.scale = scale
        pygame.font.init()
        self.font_small = pygame.font.SysFont("monospace", max(6, int(scale * 0.7)), bold=True)
        self.font_large = pygame.font.SysFont("monospace", max(8, int(scale * 1.0)), bold=True)
        width = MATRIX_WIDTH * scale
        height = (MATRIX_HEIGHT + DOT_ROW_HEIGHT) * scale
        self.screen = pygame.display.set_mode((width, height))
        pygame.display.set_caption("Matrix Display Simulator")

    def draw_frame(self, local_commands, current_commands, dot_count, active_dot_index):
        self.screen.fill((0, 0, 0))
        self._draw_commands(local_commands, offset_x=0)
        self._draw_commands(current_commands, offset_x=MATRIX_WIDTH // 2)
        self._draw_dots(dot_count, active_dot_index)
        pygame.display.flip()

    def dot_index_at(self, pos):
        """Map a mouse click position to a dot index, or None if outside the dot row."""
        x, y = pos
        dot_row_y = MATRIX_HEIGHT * self.scale
        if y < dot_row_y:
            return None
        return (x // self.scale) // DOT_SPACING

    def _draw_commands(self, commands, offset_x):
        for command in commands:
            if isinstance(command, Text):
                font = self.font_large if command.size == "large" else self.font_small
                surface = font.render(command.text, True, _color(command.color))
                self.screen.blit(surface, ((offset_x + command.x) * self.scale, command.y * self.scale))
            elif isinstance(command, Icon):
                color = _color(command.color)
                center = (
                    (offset_x + command.x) * self.scale + self.scale * 3,
                    command.y * self.scale + self.scale * 3,
                )
                pygame.draw.circle(self.screen, color, center, self.scale * 3)

    def _draw_dots(self, count, active_index):
        y = MATRIX_HEIGHT * self.scale + self.scale
        for index in range(count):
            x = index * DOT_SPACING * self.scale + self.scale
            color = (60, 255, 90) if index == active_index else (60, 60, 60)
            pygame.draw.circle(self.screen, color, (x, y), max(2, self.scale // 3))
