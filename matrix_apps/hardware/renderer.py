import displayio
from adafruit_display_text.label import Label

from ..core.schedule import is_display_off
from ..core.draw_commands import Text, Icon, EMPTY_FRAME
from ..core.layout import ICON_AREA_X


def _parse_color(hex_color):
    return int(hex_color.lstrip("#"), 16)


class Renderer:
    """Draws the local clock, current cycling app, and indicator dots onto the display.

    Consumes the local clock's flat Text list and the current app's AppFrame
    (see core.draw_commands / core.layout) and composites them into real
    displayio.Label objects — the only place displayio/adafruit_bitmap_font
    are touched for app content.

    Fully blanks the panel while the display shutdown window is active.
    """

    def __init__(self, display, local_clock_app, app_cycler, font_small, font_large, off_start_hour=None, off_end_hour=None):
        self.display = display
        self.local_clock_app = local_clock_app
        self.app_cycler = app_cycler
        self.font_small = font_small
        self.font_large = font_large
        self.off_start_hour = off_start_hour
        self.off_end_hour = off_end_hour
        self.root_group = displayio.Group()
        self.display.root_group = self.root_group

    def render(self, now):
        self.root_group.hidden = is_display_off(
            now, self.off_start_hour, self.off_end_hour, self.local_clock_app.tz_name
        )
        if self.root_group.hidden:
            return

        while len(self.root_group) > 0:
            self.root_group.pop()

        self.root_group.append(self._build_group(self.local_clock_app.render(now), offset_x=0))

        current = self.app_cycler.current_app(now)
        frame = current.render(now) if current is not None else EMPTY_FRAME
        if frame.icon is not None:
            self.root_group.append(self._build_group([frame.icon], offset_x=ICON_AREA_X))
        self.root_group.append(self._build_group(frame.rows, offset_x=0))

        self.root_group.append(self._indicator_dots(now))

    def _build_group(self, commands, offset_x=0, offset_y=0):
        """Build a displayio.Group of Labels for the Text and Icon commands, shifted by (offset_x, offset_y).

        Labels are anchored top-left, so (x, y) is the glyph cell's top-left. Text sizes are looked up strictly:
        any size other than "small" or "large" raises KeyError. Icons draw as a "[name]" label in the small font.
        Other command types are skipped.
        """
        group = displayio.Group()
        for command in commands:
            if isinstance(command, Text):
                font = {"small": self.font_small, "large": self.font_large}[command.size]
                text = command.text
            elif isinstance(command, Icon):
                # TODO: real pixel icon bitmaps; placeholder label until then.
                font = self.font_small
                text = "[%s]" % command.name
            else:
                continue
            group.append(
                Label(
                    font,
                    text=text,
                    color=_parse_color(command.color),
                    # Label centres text on y by default (offset by half the font ascent); anchoring the
                    # top-left puts (x, y) at the glyph cell's top-left, as the simulator draws it.
                    anchor_point=(0, 0),
                    anchored_position=(offset_x + command.x, offset_y + command.y),
                )
            )
        return group

    def _indicator_dots(self, now):
        active = self.app_cycler.active_apps(now)
        dots = displayio.Group()
        for index, _app in enumerate(active):
            dot = displayio.Group(x=index * 4, y=30)
            dots.append(dot)
        return dots
