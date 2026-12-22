import time

import displayio
from adafruit_display_text.label import Label

from ..core.app_faults import APP_ERRORS
from ..core.color_order import panel_color, scale_color
from ..core.draw_commands import EMPTY_FRAME, Grid, Icon, Text
from ..core.layout import ICON_AREA_X
from ..core.message import message_rows, splash_lines
from ..core.pixel_icons import icon_layer_rows, icon_palette_colors
from ..core.schedule import is_display_off, is_night


def _text_group(commands, font_small, font_large, to_color, offset_x=0, offset_y=0):
    """A displayio.Group of Labels for the Text commands, shifted by (offset_x, offset_y); other commands are skipped.

    Labels are anchored top-left, so (x, y) is the glyph cell's top-left. `to_color` turns a "#rrggbb" string into the
    integer to send to the panel. Any size other than "small" or "large" raises KeyError.
    """
    group = displayio.Group()
    for command in commands:
        if not isinstance(command, Text):
            continue
        font = {"small": font_small, "large": font_large}[command.size]
        group.append(
            Label(
                font,
                text=command.text,
                color=to_color(command.color),
                # Label centres text on y by default (offset by half the font ascent); anchoring the
                # top-left puts (x, y) at the glyph cell's top-left, as the simulator draws it.
                anchor_point=(0, 0),
                anchored_position=(offset_x + command.x, offset_y + command.y),
            )
        )
    return group


def draw_message(display, root_group, font_small, font_large, lines, color_mode, brightness, status=None):
    """Replace what `root_group` holds with `lines` (see core.message.message_rows) and refresh `display` once.

    `status`, when given, is a Text command (see core.message.status_row) drawn with the lines but outside their
    centred block.

    Colours are scaled by `brightness` and put in the panel's channel order `color_mode`. Used for a message shown
    while the main loop is busy or has not started, so it is drawn and refreshed here and not by Renderer.render.
    """

    def to_color(hex_color):
        return panel_color(scale_color(int(hex_color.lstrip("#"), 16), brightness), color_mode)

    while len(root_group) > 0:
        root_group.pop()
    rows = message_rows(lines) + ([status] if status is not None else [])
    root_group.append(_text_group(rows, font_small, font_large, to_color))
    display.refresh()


def draw_splash(display, font_small, font_large, release, color_mode, brightness, status=None):
    """Show MATRIX over `release` (or "dev" when None) on `display`, in a root group of its own, and refresh once.

    `status`, when given, is a Text command (see core.message.status_row) drawn on the bottom row of the splash.

    The Renderer later replaces the root group, so the first frame it draws takes the splash's place.
    """
    root_group = displayio.Group()
    display.root_group = root_group
    draw_message(display, root_group, font_small, font_large, splash_lines(release), color_mode, brightness, status)


class Renderer:
    """Draws the local clock, current cycling app, and indicator dots onto the display.

    Consumes the local clock's flat Text list and the current app's AppFrame
    (see core.draw_commands / core.layout). Text is composited into real
    displayio.Label objects, and Icon commands into cached displayio.TileGrid
    objects (see _icon_tile), and Grid commands into a cached TileGrid (see _grid_tile). This is the only place
    displayio/adafruit_bitmap_font are touched for app content.

    show_message() shows a short message (such as UPDATING) alone on the panel while the main loop is busy, and
    draw_splash() shows the start-up splash before the Renderer exists.

    Colours are sent through core.color_order, so apps design in plain "#rrggbb" and the panel's channel
    order (color_mode) is applied here. Fully blanks the panel while the display shutdown window is active.
    """

    def __init__(
        self,
        display,
        local_clock_app,
        app_cycler,
        font_small,
        font_large,
        off_start_hour=None,
        off_end_hour=None,
        color_mode="RGB",
        brightness=1.0,
        night=None,
    ):
        """Set up the root group on `display` and store the fonts, shutdown window and panel channel order.

        off_start_hour and off_end_hour bound the hours (local time, from the clock's timezone) during which
        the panel is blanked; the window is never active unless both are set. color_mode is one of
        core.color_order.COLOR_MODES and defaults to "RGB" (no channel swap). The display is expected to
        have auto_refresh=False. brightness (0.0 to 1.0, default 1.0) scales every colour sent to the panel.
        night is None or the window from core.schedule.check_night: while it is active only the clock is drawn,
        at the window's own brightness in place of `brightness`.
        """
        self.display = display
        self.local_clock_app = local_clock_app
        self.app_cycler = app_cycler
        self.font_small = font_small
        self.font_large = font_large
        self.off_start_hour = off_start_hour
        self.off_end_hour = off_end_hour
        self.color_mode = color_mode  # channel order of the panel, see core.color_order
        self.refresh_seconds = 0.0  # total time spent in display.refresh(), for the frame rate log
        self.day_brightness = brightness
        self.night = night
        self.brightness = brightness  # the one _parse_color uses; render() sets it for the frame it draws
        self.root_group = displayio.Group()
        self.display.root_group = self.root_group
        self._icon_tiles = {}  # (icon name, colour) -> its TileGrid, built on first use
        self._grid_key = None  # (rows, colours) of the last Grid drawn, and its TileGrid
        self._grid_tile_cache = None

    def render(self, now):
        """Draws the clock, current app, and indicator dots for `now`, then refreshes the panel.

        The app's icon is drawn as a TileGrid via _icon_tile, its Text rows as Labels via _build_group, and
        its Grid rows as TileGrids via _grid_tile. During the off window the root group is hidden and the panel is
        refreshed to go dark. During night mode only the clock is drawn, at the night brightness.

        An app that raises, or whose frame cannot be drawn, is set aside by the cycler: this frame shows the clock
        and the indicator dots alone, and the next one the next app.
        """
        self.root_group.hidden = is_display_off(
            now, self.off_start_hour, self.off_end_hour, self.local_clock_app.tz_name
        )
        if self.root_group.hidden:
            self._refresh()
            return

        while len(self.root_group) > 0:
            self.root_group.pop()

        tz_name = self.local_clock_app.tz_name
        if is_night(now, self.night, tz_name):
            # Only Labels are built at the night brightness, so no cached icon or grid tile is ever made dim.
            self.brightness = self.night[2]
            self.root_group.append(self._build_group(self.local_clock_app.render(now), offset_x=0))
            self._refresh()
            return
        self.brightness = self.day_brightness

        current = self.app_cycler.current_app(now)
        frame, layers = EMPTY_FRAME, []
        if current is not None:
            try:
                app_frame = current.render(now)
                layers = self._frame_layers(app_frame)
                frame = app_frame
            except APP_ERRORS as error:
                self.app_cycler.set_aside(current, now, error)

        # A full screen frame takes over the panel, so the clock is left out.
        if not frame.fullscreen:
            self.root_group.append(self._build_group(self.local_clock_app.render(now), offset_x=0))
        for layer in layers:
            self.root_group.append(layer)

        self.root_group.append(self._indicator_dots(now))

        # The display is created with auto_refresh=False, so nothing reaches the panel until this call.
        self._refresh()

    def _frame_layers(self, frame):
        """The displayio objects that draw an AppFrame: its icon (left out of a full screen frame), Text rows and Grid.

        All of them are built before any is put on the panel, so a frame that cannot be drawn leaves nothing behind.
        """
        layers = []
        if not frame.fullscreen:
            if isinstance(frame.icon, Icon):
                layers.append(self._icon_tile(frame.icon, offset_x=ICON_AREA_X))
            elif frame.icon is not None:
                layers.append(self._build_group([frame.icon], offset_x=ICON_AREA_X))
        layers.append(self._build_group(frame.rows, offset_x=0))
        for command in frame.rows:
            if isinstance(command, Grid):
                layers.append(self._grid_tile(command))
        return layers

    def _refresh(self):
        """Send the frame to the panel, adding the time it takes to refresh_seconds (read by the frame rate log)."""
        started = time.monotonic()
        self.display.refresh()
        self.refresh_seconds += time.monotonic() - started

    def _parse_color(self, hex_color):
        """Return the integer to send for a "#rrggbb" colour: dimmed by brightness, in the panel's channel order."""
        return panel_color(scale_color(int(hex_color.lstrip("#"), 16), self.brightness), self.color_mode)

    def _icon_tile(self, command, offset_x=0):
        """Return the cached TileGrid that draws an Icon command, positioned at its (x, y).

        The tile's x is shifted by offset_x; y is not. The bitmap and palette are built once per
        (name, colour) from core.pixel_icons and reused, so a steady icon allocates nothing per frame.
        The caller appends the tile to root_group, which render() empties each frame. A TileGrid
        can be in only one group, and render() draws at most one icon per frame.
        """
        key = (command.name, command.color)
        tile = self._icon_tiles.get(key)
        if tile is None:
            tile = self._make_tile(icon_layer_rows(command.name), icon_palette_colors(command.name, command.color))
            self._icon_tiles[key] = tile
        tile.x = offset_x + command.x
        tile.y = command.y
        return tile

    def _grid_tile(self, command):
        """Return the TileGrid that draws a Grid command, positioned at its (x, y).

        Only the latest Grid's tile is kept, keyed by its rows and colours: an unchanged grid reuses
        its tile without building a new one, and a changed one replaces the old tile so the memory is
        freed. The caller appends the tile to root_group, which render() empties each frame; a
        frame is drawn with at most one Grid.
        """
        key = (tuple(command.rows), tuple(command.colors))
        if key != self._grid_key:
            # Free the old tile before the new one is built, and forget its key in case building the new one fails.
            self._grid_tile_cache = self._grid_key = None
            self._grid_tile_cache = self._make_tile(command.rows, command.colors)
            self._grid_key = key
        tile = self._grid_tile_cache
        tile.x = command.x
        tile.y = command.y
        return tile

    def _make_tile(self, rows, colors):
        """Build a TileGrid from rows of layer digits (ints or digit characters) and a colour per layer.

        A colour of None (layer 0, or any layer the icon or grid does not use) is made transparent. The bitmap is as
        wide as the widest row.
        """
        bitmap = displayio.Bitmap(max(len(row) for row in rows), len(rows), len(colors))
        for y, row in enumerate(rows):
            for x, value in enumerate(row):
                bitmap[x, y] = int(value)
        palette = displayio.Palette(len(colors))
        for index, color in enumerate(colors):
            if color is None:
                palette.make_transparent(index)
            else:
                palette[index] = self._parse_color(color)
        return displayio.TileGrid(bitmap, pixel_shader=palette)

    def _build_group(self, commands, offset_x=0, offset_y=0):
        """Build a displayio.Group of Labels for the Text commands, shifted by (offset_x, offset_y).

        Labels are anchored top-left, so (x, y) is the glyph cell's top-left. Text sizes are looked up strictly:
        any size other than "small" or "large" raises KeyError. Other command types are skipped, including
        Icon and Grid commands, which are drawn by _icon_tile and _grid_tile instead.
        """
        return _text_group(commands, self.font_small, self.font_large, self._parse_color, offset_x, offset_y)

    def show_message(self, lines, now):
        """Show `lines`, a list of (text, size) pairs, alone on the panel at once, and refresh it.

        Used while the main loop is busy, so the panel says what is happening instead of holding a stale frame. now is
        the timezone-aware time that decides the brightness and the off window. The message is drawn at the night
        brightness inside the night window and at the day brightness otherwise, and is not drawn at all while the
        display is off, so a dark panel stays dark. Otherwise the root group is un-hidden, as render() may have hidden
        it in an earlier off window, and the next render() draws its normal frame over the message.
        """
        tz_name = self.local_clock_app.tz_name
        if is_display_off(now, self.off_start_hour, self.off_end_hour, tz_name):
            return
        brightness = self.night[2] if is_night(now, self.night, tz_name) else self.day_brightness
        self.root_group.hidden = False  # render() hid the group in the off window, which may have ended since
        draw_message(
            self.display, self.root_group, self.font_small, self.font_large, lines, self.color_mode, brightness
        )

    def blank_panel(self):
        """Turn the panel off entirely, as the hardware's own on/off switch (the display's brightness at 0), without
        touching what is drawn. Used while an update writes the flash, which can disturb the panel's scan; the panel
        is lit again by restore_panel(), or by the restart that ends the update."""
        self.display.brightness = 0.0

    def restore_panel(self):
        """Turn the panel on again after blank_panel(). What shows is the last thing drawn until the next render()."""
        self.display.brightness = 1.0

    def _indicator_dots(self, now):
        active = self.app_cycler.active_apps(now)
        dots = displayio.Group()
        for index, _app in enumerate(active):
            dot = displayio.Group(x=index * 4, y=30)
            dots.append(dot)
        return dots
