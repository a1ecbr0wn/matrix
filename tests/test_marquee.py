from matrix_apps.core.draw_commands import AppFrame, Icon, Text
from matrix_apps.core.marquee import NoDataMarquee


def test_short_text_renders_statically_centered():
    # "NO DATA" = 7 chars * 4px = 28px, fits the 64px strip — centered, no scrolling.
    marquee = NoDataMarquee("NO DATA")
    frames = [marquee.render() for _ in range(3)]
    assert frames == [
        AppFrame(icon=None, rows=[Text(x=18, y=16, text="NO DATA", color="#a0a0a0", size="small")])
    ] * 3


def test_long_text_scrolls_one_pixel_per_render():
    # 17 chars * 4px = 68px > 64px viewport — scrolls in from the right edge.
    marquee = NoDataMarquee("NO EXAMPLE DATA X")
    positions = [marquee.render().rows[0].x for _ in range(3)]
    assert positions == [64, 63, 62]


def test_long_text_wraps_after_clearing_the_display():
    # Wraps back to x=64 once the text has fully cleared the left edge
    # (offset < -68), so the lowest position seen is -68.
    marquee = NoDataMarquee("NO EXAMPLE DATA X")
    positions = [marquee.render().rows[0].x for _ in range(200)]
    assert min(positions) == -68
    assert 64 in positions[1:]


def test_icon_passthrough_keeps_app_icon_during_no_data():
    marquee = NoDataMarquee("NO DATA")
    icon = Icon(x=1, y=2, name="sun", color="#3cff5a")
    assert marquee.render(icon=icon).icon == icon
