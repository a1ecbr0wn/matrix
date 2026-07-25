from matrix_apps.core.scroll import ScrollState


def test_no_scroll_needed_when_text_fits():
    state = ScrollState(text_width=20, viewport_width=32)
    assert state.needs_scroll() is False


def test_scroll_needed_when_text_overflows():
    state = ScrollState(text_width=64, viewport_width=32)
    assert state.needs_scroll() is True


def test_advance_moves_offset_left():
    state = ScrollState(text_width=64, viewport_width=32, speed_px_per_frame=2)
    start_offset = state.offset
    state.advance()
    assert state.offset == start_offset - 2


def test_advance_wraps_when_text_scrolls_fully_offscreen():
    state = ScrollState(text_width=40, viewport_width=32, speed_px_per_frame=5)
    state.offset = -39  # one more step goes past -text_width (-40)
    state.advance()
    assert state.offset == state.viewport_width


def test_advance_is_noop_when_no_scroll_needed():
    state = ScrollState(text_width=10, viewport_width=32)
    state.advance()
    assert state.offset == 32
