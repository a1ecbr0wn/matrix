"""Tests for hardware.renderer with displayio and adafruit_display_text replaced by small fakes."""

import importlib
import sys
import types
from datetime import datetime
from datetime import timezone as dt_timezone

import pytest

from matrix_apps.apps.weather import WeatherApp
from matrix_apps.core.draw_commands import AppFrame, Grid, Icon, Text
from matrix_apps.core.schedule import check_night
from matrix_apps.core.state import AppCycler

NOW = datetime(2024, 1, 1, 9, 0, 0, tzinfo=dt_timezone.utc)
CLOCK_TEXT = Text(x=2, y=0, text="CLOCK", color="#3c8cff", size="small")
ROW_TEXT = Text(x=0, y=16, text="ROW", color="#3cff5a", size="small")
GRID = Grid(x=3, y=17, rows=["12", "21"], colors=[None, "#102030", "#405060"])
OTHER_GRID = Grid(x=0, y=2, rows=["11", "11"], colors=[None, "#0e6b2a"])
ICON = Icon(x=8, y=2, name="sun", color="#ffffff")


class FakeGroup:
    def __init__(self, x=0, y=0):
        self.x = x
        self.y = y
        self.hidden = False
        self._items = []

    def append(self, item):
        self._items.append(item)

    def pop(self):
        return self._items.pop()

    def __len__(self):
        return len(self._items)

    def __iter__(self):
        return iter(self._items)


class FakeBitmap:
    created = 0

    def __init__(self, width, height, value_count):
        FakeBitmap.created += 1
        self.width = width
        self.height = height
        self.value_count = value_count
        self.pixels = {}

    def __setitem__(self, key, value):
        assert value < self.value_count
        self.pixels[key] = value


class FakePalette:
    def __init__(self, count):
        self.count = count
        self.colors = {}
        self.transparent = set()

    def __setitem__(self, index, color):
        self.colors[index] = color

    def make_transparent(self, index):
        self.transparent.add(index)


class FakeTileGrid:
    def __init__(self, bitmap, pixel_shader=None):
        self.bitmap = bitmap
        self.pixel_shader = pixel_shader
        self.x = 0
        self.y = 0


class FakeLabel:
    def __init__(self, font, text="", color=0, anchor_point=(0, 0), anchored_position=(0, 0)):
        self.text = text
        self.color = color
        self.anchored_position = anchored_position


class FakeClock:
    tz_name = None  # times are read as passed (UTC), so the tests need no timezone data

    def render(self, now):
        return [CLOCK_TEXT]


class FakeApp:
    def __init__(self, frame):
        self.frame = frame

    def render(self, now):
        return self.frame


class FakeCycler:
    def __init__(self, app):
        self.app = app
        self.set_aside_calls = []

    def current_app(self, now):
        return self.app

    def active_apps(self, now):
        return [self.app]

    def set_aside(self, app, now, error):
        self.set_aside_calls.append((app, now, error))


@pytest.fixture
def renderer_module(monkeypatch):
    displayio = types.ModuleType("displayio")
    displayio.Group = FakeGroup
    displayio.Bitmap = FakeBitmap
    displayio.Palette = FakePalette
    displayio.TileGrid = FakeTileGrid
    label_module = types.ModuleType("adafruit_display_text.label")
    label_module.Label = FakeLabel
    package = types.ModuleType("adafruit_display_text")
    package.label = label_module
    monkeypatch.setitem(sys.modules, "displayio", displayio)
    monkeypatch.setitem(sys.modules, "adafruit_display_text", package)
    monkeypatch.setitem(sys.modules, "adafruit_display_text.label", label_module)
    sys.modules.pop("matrix_apps.hardware.renderer", None)
    FakeBitmap.created = 0
    yield importlib.import_module("matrix_apps.hardware.renderer")
    sys.modules.pop("matrix_apps.hardware.renderer", None)


class FakeDisplay:
    root_group = None
    refreshes = 0
    brightness = 1.0

    def refresh(self):
        self.refreshes += 1


def _renderer(module, frame, **options):
    return module.Renderer(
        FakeDisplay(), FakeClock(), FakeCycler(FakeApp(frame)), "small-font", "large-font", **options
    )


def _leaves(group):
    for item in group:
        if isinstance(item, FakeGroup):
            yield from _leaves(item)
        else:
            yield item


def _texts(renderer):
    return [leaf.text for leaf in _leaves(renderer.root_group) if isinstance(leaf, FakeLabel)]


def _tiles(renderer):
    return [leaf for leaf in _leaves(renderer.root_group) if isinstance(leaf, FakeTileGrid)]


def test_a_normal_frame_is_drawn_with_the_clock_icon_and_rows(renderer_module):
    renderer = _renderer(renderer_module, AppFrame(icon=ICON, rows=[ROW_TEXT]))
    renderer.render(NOW)
    assert _texts(renderer) == ["CLOCK", "ROW"]
    assert len(_tiles(renderer)) == 1


def test_a_full_screen_frame_is_drawn_without_the_clock_or_the_icon(renderer_module):
    renderer = _renderer(renderer_module, AppFrame(icon=ICON, rows=[ROW_TEXT], fullscreen=True))
    renderer.render(NOW)
    assert _texts(renderer) == ["ROW"]
    assert _tiles(renderer) == []


def test_a_full_screen_frame_keeps_the_indicator_dots_and_refreshes(renderer_module):
    renderer = _renderer(renderer_module, AppFrame(icon=None, rows=[], fullscreen=True))
    renderer.render(NOW)
    dots = list(renderer.root_group)[-1]
    assert len(dots) == 1
    assert renderer.display.refreshes == 1


def test_the_clock_returns_when_the_next_frame_is_not_full_screen(renderer_module):
    renderer = _renderer(renderer_module, AppFrame(icon=None, rows=[ROW_TEXT], fullscreen=True))
    renderer.render(NOW)
    renderer.app_cycler.app.frame = AppFrame(icon=None, rows=[ROW_TEXT])
    renderer.render(NOW)
    assert _texts(renderer) == ["CLOCK", "ROW"]


def test_an_icon_is_a_tile_in_the_icon_area(renderer_module):
    renderer = _renderer(renderer_module, AppFrame(icon=ICON, rows=[]))
    renderer.render(NOW)
    (tile,) = _tiles(renderer)
    assert (tile.x, tile.y) == (32 + ICON.x, ICON.y)
    assert tile.pixel_shader.transparent == {0}


def test_a_grid_is_a_tile_at_its_position_with_its_colours(renderer_module):
    renderer = _renderer(renderer_module, AppFrame(icon=None, rows=[ROW_TEXT, GRID]))
    renderer.render(NOW)
    (tile,) = _tiles(renderer)
    assert (tile.x, tile.y) == (3, 17)
    assert tile.bitmap.pixels == {(0, 0): 1, (1, 0): 2, (0, 1): 2, (1, 1): 1}
    assert (tile.bitmap.width, tile.bitmap.height) == (2, 2)
    assert tile.pixel_shader.colors == {1: 0x102030, 2: 0x405060}
    assert tile.pixel_shader.transparent == {0}
    assert _texts(renderer) == ["CLOCK", "ROW"]


def test_an_unchanged_grid_is_reused_and_allocates_nothing(renderer_module):
    renderer = _renderer(renderer_module, AppFrame(icon=None, rows=[GRID]))
    renderer.render(NOW)
    (first,) = _tiles(renderer)
    created = FakeBitmap.created
    renderer.render(NOW)
    (second,) = _tiles(renderer)
    assert second is first
    assert FakeBitmap.created == created


def test_a_grid_equal_to_the_last_but_built_afresh_is_reused(renderer_module):
    renderer = _renderer(renderer_module, AppFrame(icon=None, rows=[GRID]))
    renderer.render(NOW)
    (first,) = _tiles(renderer)
    renderer.app_cycler.app.frame = AppFrame(icon=None, rows=[Grid(GRID.x, GRID.y, list(GRID.rows), list(GRID.colors))])
    renderer.render(NOW)
    assert _tiles(renderer) == [first]


def test_a_changed_grid_replaces_the_old_tile(renderer_module):
    renderer = _renderer(renderer_module, AppFrame(icon=None, rows=[GRID]))
    renderer.render(NOW)
    (first,) = _tiles(renderer)
    renderer.app_cycler.app.frame = AppFrame(icon=None, rows=[OTHER_GRID])
    renderer.render(NOW)
    (second,) = _tiles(renderer)
    assert second is not first
    assert (second.x, second.y) == (0, 2)
    assert second.bitmap.pixels == {(0, 0): 1, (1, 0): 1, (0, 1): 1, (1, 1): 1}


def test_a_grid_in_a_full_screen_frame_is_drawn(renderer_module):
    renderer = _renderer(renderer_module, AppFrame(icon=None, rows=[OTHER_GRID], fullscreen=True))
    renderer.render(NOW)
    assert len(_tiles(renderer)) == 1
    assert _texts(renderer) == []


def test_brightness_dims_the_colours_sent_to_the_panel(renderer_module):
    renderer = _renderer(renderer_module, AppFrame(icon=None, rows=[GRID]))
    renderer.day_brightness = 0.5
    renderer.render(NOW)
    (tile,) = _tiles(renderer)
    assert tile.pixel_shader.colors == {1: 0x081018, 2: 0x202830}


def test_full_brightness_is_the_default(renderer_module):
    renderer = _renderer(renderer_module, AppFrame(icon=None, rows=[GRID]))
    assert renderer.day_brightness == 1.0


NIGHT_AT_NINE = check_night({"start": "08:00", "end": "10:00", "brightness": 0.5})  # NOW is 09:00 UTC
NIGHT_LATER = check_night({"start": "20:00", "end": "22:00", "brightness": 0.5})


def _clock_colour(renderer):
    label = next(leaf for leaf in _leaves(renderer.root_group) if isinstance(leaf, FakeLabel))  # the clock is first
    return label.color


def test_at_night_only_the_clock_is_drawn_at_the_night_brightness(renderer_module):
    frame = AppFrame(icon=ICON, rows=[ROW_TEXT, GRID])
    renderer = _renderer(renderer_module, frame, night=NIGHT_AT_NINE)
    renderer.render(NOW)
    assert _texts(renderer) == ["CLOCK"]
    assert _tiles(renderer) == []
    assert len(renderer.root_group) == 1  # the clock group only: no indicator dots
    assert _clock_colour(renderer) == 0x1E4680  # #3c8cff at 0.5, in "RGB" order
    assert renderer.display.refreshes == 1


def test_a_full_screen_frame_does_not_override_night(renderer_module):
    renderer = _renderer(renderer_module, AppFrame(icon=None, rows=[ROW_TEXT], fullscreen=True), night=NIGHT_AT_NINE)
    renderer.render(NOW)
    assert _texts(renderer) == ["CLOCK"]


def test_at_night_the_app_is_not_asked_for_a_frame(renderer_module):
    class Exploding:
        def render(self, now):
            raise AssertionError("rendered")

    renderer = _renderer(renderer_module, None, night=NIGHT_AT_NINE)
    renderer.app_cycler.app = Exploding()
    renderer.render(NOW)
    assert _texts(renderer) == ["CLOCK"]


def test_night_replaces_the_day_brightness(renderer_module):
    renderer = _renderer(renderer_module, AppFrame(icon=None, rows=[]), night=NIGHT_AT_NINE, brightness=0.8)
    renderer.render(NOW)
    assert _clock_colour(renderer) == 0x1E4680


def test_outside_the_window_the_day_brightness_and_the_whole_frame_return(renderer_module):
    renderer = _renderer(
        renderer_module, AppFrame(icon=ICON, rows=[ROW_TEXT, GRID]), night=NIGHT_AT_NINE, brightness=0.8
    )
    renderer.render(NOW)
    renderer.night = NIGHT_LATER
    renderer.render(NOW)
    assert _texts(renderer) == ["CLOCK", "ROW"]
    assert len(_tiles(renderer)) == 2
    assert _clock_colour(renderer) != 0x1E4680
    (_, grid_tile) = _tiles(renderer)
    assert grid_tile.pixel_shader.colors == {1: 0x0D1A26, 2: 0x33404D}  # at 0.8, not at the night 0.5


def test_a_tile_cached_by_day_is_not_rebuilt_dim_by_night(renderer_module):
    renderer = _renderer(renderer_module, AppFrame(icon=ICON, rows=[]), night=NIGHT_LATER)
    renderer.render(NOW)
    (icon_tile,) = _tiles(renderer)
    renderer.night = NIGHT_AT_NINE
    renderer.render(NOW)
    renderer.night = NIGHT_LATER
    renderer.render(NOW)
    assert _tiles(renderer) == [icon_tile]


def test_the_off_window_wins_over_night(renderer_module):
    renderer = _renderer(
        renderer_module, AppFrame(icon=None, rows=[ROW_TEXT]), night=NIGHT_AT_NINE, off_start_hour=8, off_end_hour=10
    )
    renderer.render(NOW)
    assert renderer.root_group.hidden is True
    assert _texts(renderer) == []


def test_no_night_entry_changes_nothing(renderer_module):
    renderer = _renderer(renderer_module, AppFrame(icon=None, rows=[ROW_TEXT]))
    renderer.render(NOW)
    assert _texts(renderer) == ["CLOCK", "ROW"]


def test_a_night_brightness_of_zero_draws_a_black_clock(renderer_module):
    dark = check_night({"start": "08:00", "end": "10:00", "brightness": 0})
    renderer = _renderer(renderer_module, AppFrame(icon=None, rows=[ROW_TEXT]), night=dark)
    renderer.render(NOW)
    assert _texts(renderer) == ["CLOCK"]
    assert _clock_colour(renderer) == 0


# --- messages shown while the main loop is busy


def _first_label_colour(group):
    return next(leaf for leaf in _leaves(group) if isinstance(leaf, FakeLabel)).color


def _white_at(brightness):
    from matrix_apps.core.color_order import panel_color, scale_color

    return panel_color(scale_color(0xFFFFFF, brightness), "RGB")


def test_the_splash_is_drawn_in_a_root_group_of_its_own_and_refreshed_once(renderer_module):
    display = FakeDisplay()
    renderer_module.draw_splash(display, "small-font", "large-font", "v0.4.1", "RGB", 1.0)
    assert [leaf.text for leaf in _leaves(display.root_group) if isinstance(leaf, FakeLabel)] == ["MATRIX", "v0.4.1"]
    assert display.refreshes == 1


def test_the_splash_of_a_board_with_no_release_says_dev(renderer_module):
    display = FakeDisplay()
    renderer_module.draw_splash(display, "small-font", "large-font", None, "RGB", 1.0)
    assert [leaf.text for leaf in _leaves(display.root_group) if isinstance(leaf, FakeLabel)][1] == "dev"


def test_the_splash_is_dimmed_by_the_brightness_it_is_given(renderer_module):
    display = FakeDisplay()
    renderer_module.draw_splash(display, "small-font", "large-font", "v0.4.1", "RGB", 0.5)
    assert _first_label_colour(display.root_group) == _white_at(0.5)


def test_the_splash_draws_a_status_row_beside_its_own_rows(renderer_module):
    from matrix_apps.core.message import status_row

    display = FakeDisplay()
    renderer_module.draw_splash(display, "small-font", "large-font", "v0.4.1", "RGB", 1.0, status_row("no wifi"))
    texts = [leaf.text for leaf in _leaves(display.root_group) if isinstance(leaf, FakeLabel)]
    assert texts == ["MATRIX", "v0.4.1", "no wifi"]
    assert display.refreshes == 1


def test_the_status_row_does_not_move_the_splash_rows(renderer_module):
    from matrix_apps.core.message import status_row

    plain, with_status = FakeDisplay(), FakeDisplay()
    renderer_module.draw_splash(plain, "small-font", "large-font", "v0.4.1", "RGB", 1.0)
    renderer_module.draw_splash(with_status, "small-font", "large-font", "v0.4.1", "RGB", 1.0, status_row("no wifi"))
    labels = lambda display: [leaf for leaf in _leaves(display.root_group) if isinstance(leaf, FakeLabel)]
    assert [(leaf.text, leaf.anchored_position) for leaf in labels(with_status)[:2]] == [
        (leaf.text, leaf.anchored_position) for leaf in labels(plain)
    ]


def test_the_renderer_replaces_the_splash_with_its_own_root_group(renderer_module):
    display = FakeDisplay()
    renderer_module.draw_splash(display, "small-font", "large-font", "v0.4.1", "RGB", 1.0)
    splash = display.root_group
    renderer = renderer_module.Renderer(
        display, FakeClock(), FakeCycler(FakeApp(AppFrame(icon=None, rows=[ROW_TEXT]))), "small-font", "large-font"
    )
    assert display.root_group is renderer.root_group
    assert display.root_group is not splash


def test_a_message_replaces_the_frame_and_the_next_render_draws_the_frame_again(renderer_module):
    renderer = _renderer(renderer_module, AppFrame(icon=None, rows=[ROW_TEXT]))
    renderer.render(NOW)
    assert renderer.display.refreshes == 1
    renderer.show_message([("UPDATING", "large")], NOW)
    assert _texts(renderer) == ["UPDATING"]
    assert renderer.display.refreshes == 2
    renderer.render(NOW)
    assert _texts(renderer) == ["CLOCK", "ROW"]


def test_a_message_is_drawn_at_the_day_brightness_outside_the_night_window(renderer_module):
    renderer = _renderer(renderer_module, AppFrame(icon=None, rows=[]), night=NIGHT_LATER, brightness=0.8)
    renderer.show_message([("UPDATING", "large")], NOW)
    assert _first_label_colour(renderer.root_group) == _white_at(0.8)


def test_a_message_is_drawn_at_the_night_brightness_inside_the_night_window(renderer_module):
    renderer = _renderer(renderer_module, AppFrame(icon=None, rows=[]), night=NIGHT_AT_NINE, brightness=0.8)
    renderer.show_message([("UPDATING", "large")], NOW)
    assert _first_label_colour(renderer.root_group) == _white_at(0.5)


def test_a_message_is_not_drawn_while_the_display_is_off(renderer_module):
    renderer = _renderer(renderer_module, AppFrame(icon=None, rows=[ROW_TEXT]), off_start_hour=8, off_end_hour=10)
    renderer.show_message([("UPDATING", "large")], NOW)  # NOW is 09:00 UTC, inside the off window
    assert _texts(renderer) == []
    assert renderer.display.refreshes == 0


def test_a_message_shows_a_group_that_the_off_window_had_hidden(renderer_module):
    renderer = _renderer(renderer_module, AppFrame(icon=None, rows=[ROW_TEXT]), off_start_hour=8, off_end_hour=10)
    renderer.render(NOW)  # inside the off window: the group is hidden
    assert renderer.root_group.hidden is True
    later = NOW.replace(hour=11)  # the window has ended by the time the update starts
    renderer.show_message([("UPDATING", "large")], later)
    assert renderer.root_group.hidden is False
    assert _texts(renderer) == ["UPDATING"]


def test_the_panel_is_turned_off_and_on_through_the_displays_brightness(renderer_module):
    renderer = _renderer(renderer_module, AppFrame(icon=None, rows=[]))
    renderer.blank_panel()
    assert renderer.display.brightness == 0.0
    renderer.restore_panel()
    assert renderer.display.brightness == 1.0


def test_blanking_the_panel_leaves_what_is_drawn_alone(renderer_module):
    renderer = _renderer(renderer_module, AppFrame(icon=None, rows=[]))
    renderer.show_message([("UPDATING", "large")], NOW)
    drawn = list(_leaves(renderer.root_group))
    refreshes = renderer.display.refreshes
    renderer.blank_panel()
    assert list(_leaves(renderer.root_group)) == drawn
    assert renderer.display.refreshes == refreshes


BAD_FRAMES = {
    "no frame": None,
    "bad size": AppFrame(icon=ICON, rows=[Text(x=0, y=16, text="ROW", color="#3cff5a", size="huge")]),
    "bad colour": AppFrame(icon=ICON, rows=[ROW_TEXT, Text(x=0, y=24, text="ROW", color="green", size="small")]),
    "bad icon": AppFrame(icon=Text(x=0, y=0, text="?", color="#ffffff", size="huge"), rows=[ROW_TEXT]),
    "bad grid": AppFrame(icon=None, rows=[ROW_TEXT, Grid(x=0, y=0, rows=["x"], colors=[None])], fullscreen=True),
}


@pytest.mark.parametrize("frame", BAD_FRAMES.values(), ids=BAD_FRAMES.keys())
def test_a_frame_that_cannot_be_drawn_shows_the_clock_alone_and_sets_the_app_aside(renderer_module, frame):
    renderer = _renderer(renderer_module, frame)
    renderer.render(NOW)
    assert _texts(renderer) == ["CLOCK"]
    assert _tiles(renderer) == []
    assert renderer.display.refreshes == 1
    ((app, now, _error),) = renderer.app_cycler.set_aside_calls
    assert (app, now) == (renderer.app_cycler.app, NOW)


def test_an_app_that_raises_while_drawing_is_set_aside_with_its_error(renderer_module, mocker):
    renderer = _renderer(renderer_module, None)
    error = AttributeError("'int' object has no attribute 'upper'")
    mocker.patch.object(renderer.app_cycler.app, "render", side_effect=error)
    renderer.render(NOW)
    assert _texts(renderer) == ["CLOCK"]
    assert renderer.app_cycler.set_aside_calls == [(renderer.app_cycler.app, NOW, error)]


def test_a_grid_is_drawn_again_after_another_one_could_not_be_built(renderer_module):
    renderer = _renderer(renderer_module, AppFrame(icon=None, rows=[GRID]))
    renderer.render(NOW)
    renderer.app_cycler.app.frame = BAD_FRAMES["bad grid"]
    renderer.render(NOW)
    renderer.app_cycler.app.frame = AppFrame(icon=None, rows=[GRID])
    renderer.render(NOW)
    assert len(_tiles(renderer)) == 1
    assert len(renderer.app_cycler.set_aside_calls) == 1


def test_weather_data_of_the_wrong_type_leaves_the_other_apps_showing(renderer_module, mocker):
    log = mocker.patch("matrix_apps.core.log.log")
    weather = WeatherApp("key", "London")
    weather.config_name = "weather"
    weather.temp_c, weather.condition = 9, 800
    renderer = _renderer(renderer_module, None)
    renderer.app_cycler = AppCycler([weather, FakeApp(AppFrame(icon=None, rows=[ROW_TEXT]))])
    renderer.render(NOW)
    renderer.render(NOW)
    assert _texts(renderer) == ["CLOCK", "ROW"]
    (message,) = log.call_args.args
    assert message.startswith("draw weather: AttributeError")
