import sys

import pytest

from matrix_apps.apps.wifi_qr import MAX_PAYLOAD_BYTES, WifiQrApp, qr_rows, wifi_payload
from matrix_apps.core.draw_commands import Grid, Text
from matrix_apps.core.layout import ROW1_Y, ROW2_Y


def test_a_wpa_network():
    assert wifi_payload("Guest", "secret123") == b"WIFI:T:WPA;S:Guest;P:secret123;;"


def test_the_security_defaults_to_wpa_and_hidden_to_false():
    assert wifi_payload("Guest", "secret123", "WPA", False) == wifi_payload(
        "Guest", "secret123"
    )


def test_an_open_network_has_no_password_part():
    assert wifi_payload("Cafe", None, "nopass") == b"WIFI:T:nopass;S:Cafe;;"


def test_an_open_network_ignores_a_password():
    assert wifi_payload("Cafe", "ignored-pw", "nopass") == b"WIFI:T:nopass;S:Cafe;;"


def test_a_hidden_network_adds_the_hidden_flag():
    assert (
        wifi_payload("Guest", "secret123", hidden=True)
        == b"WIFI:T:WPA;S:Guest;P:secret123;H:true;;"
    )


def test_a_hidden_open_network():
    assert (
        wifi_payload("Cafe", None, "nopass", True) == b"WIFI:T:nopass;S:Cafe;H:true;;"
    )


@pytest.mark.parametrize("char", ["\\", ";", ",", '"', ":"])
def test_each_special_character_is_escaped_in_the_name_and_the_password(char):
    payload = wifi_payload("a%sb" % char, "pass%sword" % char)
    assert payload == ("WIFI:T:WPA;S:a\\%sb;P:pass\\%sword;;" % (char, char)).encode()


def test_a_backslash_is_escaped_before_the_others():
    assert wifi_payload("a\\;b", "password1") == b"WIFI:T:WPA;S:a\\\\\\;b;P:password1;;"


def test_a_multi_byte_character_is_counted_in_bytes():
    # "é" is one character and two bytes in UTF-8.
    payload = wifi_payload("caf\u00e9", "password1")
    assert payload == "WIFI:T:WPA;S:caf\u00e9;P:password1;;".encode("utf-8")
    assert len(payload) == len("WIFI:T:WPA;S:caf\u00e9;P:password1;;") + 1


def test_the_longest_payload_that_fits_is_accepted():
    # 18 bytes of overhead around the name and the password.
    ssid = "s" * 10
    password = "p" * (MAX_PAYLOAD_BYTES - 18 - len(ssid))
    assert len(wifi_payload(ssid, password)) == MAX_PAYLOAD_BYTES


def test_a_payload_one_byte_too_long_names_its_length_and_the_limit():
    ssid = "s" * 10
    password = "p" * (MAX_PAYLOAD_BYTES - 18 - len(ssid) + 1)
    with pytest.raises(ValueError, match=r"54 bytes.*53"):
        wifi_payload(ssid, password)


def test_an_escaped_character_counts_twice_towards_the_limit():
    ssid = "s" * 10
    password = "p" * (MAX_PAYLOAD_BYTES - 18 - len(ssid) - 2) + ";"
    assert len(wifi_payload(ssid, password)) == MAX_PAYLOAD_BYTES
    with pytest.raises(ValueError, match="54 bytes"):
        wifi_payload(ssid, password + "p")


@pytest.mark.parametrize("ssid", [None, "", 5, ["a"]])
def test_a_missing_or_empty_ssid_is_rejected(ssid):
    with pytest.raises(ValueError, match="ssid"):
        wifi_payload(ssid, "password1")


def test_an_ssid_of_33_bytes_is_rejected_and_32_accepted():
    # An open network, so the payload is short enough to fit whatever the name.
    assert wifi_payload("s" * 32, None, "nopass")
    with pytest.raises(ValueError, match="ssid"):
        wifi_payload("s" * 33, None, "nopass")


def test_an_ssid_is_limited_in_bytes_not_characters():
    # 17 two-byte characters are 34 bytes.
    with pytest.raises(ValueError, match="ssid"):
        wifi_payload("\u00e9" * 17, "password1")


@pytest.mark.parametrize("security", ["WEP", "wpa", "", None, "SAE"])
def test_an_unknown_security_is_rejected(security):
    with pytest.raises(ValueError, match="security"):
        wifi_payload("Guest", "password1", security)


@pytest.mark.parametrize("password", [None, "", 12345678, "short"])
def test_a_missing_or_short_wpa_password_is_rejected(password):
    with pytest.raises(ValueError, match="password"):
        wifi_payload("Guest", password)


def test_a_password_of_7_is_rejected_and_8_accepted():
    with pytest.raises(ValueError, match="password"):
        wifi_payload("Guest", "p" * 7)
    assert wifi_payload("Guest", "p" * 8)


def test_a_password_of_64_is_rejected_and_63_accepted():
    with pytest.raises(ValueError, match="password"):
        wifi_payload("Guest", "p" * 64)
    # 63 characters is a valid password; here it is too long for the code, which is a separate error.
    with pytest.raises(ValueError, match="bytes"):
        wifi_payload("Guest", "p" * 63)


@pytest.mark.parametrize("hidden", [None, "true", 1, 0])
def test_a_hidden_that_is_not_a_boolean_is_rejected(hidden):
    with pytest.raises(ValueError, match="hidden"):
        wifi_payload("Guest", "password1", hidden=hidden)


@pytest.mark.parametrize(
    ("length", "version"),
    [(1, 1), (17, 1), (18, 2), (32, 2), (33, 3), (53, 3)],
)
def test_the_smallest_version_that_holds_the_payload_is_used(length, version):
    modules = 17 + 4 * version
    rows = qr_rows(b"x" * length)
    assert len(rows) == modules + 2


def test_a_payload_of_54_bytes_does_not_fit():
    with pytest.raises(ValueError, match="54"):
        qr_rows(b"x" * 54)


@pytest.mark.parametrize("length", [17, 18, 32, 33, 53])
def test_every_row_is_the_same_width_and_of_layer_digits(length):
    rows = qr_rows(b"x" * length)
    assert {len(row) for row in rows} == {len(rows)}
    assert set("".join(rows)) <= {"0", "1"}


def test_the_border_is_light():
    rows = qr_rows(b"hello")
    assert set(rows[0]) == set(rows[-1]) == {"1"}
    assert all(row[0] == row[-1] == "1" for row in rows)


_FINDER = ["0000000", "0111110", "0100010", "0100010", "0100010", "0111110", "0000000"]


def _finder_at(rows, top, left):
    """The 7 by 7 block of rows at (top, left), reading a dark module as 1 (the opposite of the layers)."""
    return [
        "".join("1" if char == "0" else "0" for char in row[left : left + 7])
        for row in rows[top : top + 7]
    ]


@pytest.mark.parametrize("length", [17, 32, 53])
def test_the_three_finder_patterns_are_in_the_corners(length):
    rows = qr_rows(b"x" * length)
    last = len(rows) - 1 - 7
    # The border is one module, so the code starts at 1.
    expected = [
        "1111111",
        "1000001",
        "1011101",
        "1011101",
        "1011101",
        "1000001",
        "1111111",
    ]
    assert _finder_at(rows, 1, 1) == expected
    assert _finder_at(rows, 1, last) == expected
    assert _finder_at(rows, last, 1) == expected


@pytest.mark.parametrize(("length", "version"), [(17, 1), (32, 2), (53, 3)])
def test_the_dark_module_is_where_the_standard_puts_it(length, version):
    # The standard fixes one dark module at row 4 * version + 9, column 8 (counting from the code's corner).
    # The library's index is (row, column), so the code is not transposed.
    rows = qr_rows(b"x" * length)
    assert rows[1 + 4 * version + 9][1 + 8] == "0"


def _parts(app):
    """The frame, its Text rows (one or two) and its Grid."""
    frame = app.render(None)
    texts = [row for row in frame.rows if isinstance(row, Text)]
    grids = [row for row in frame.rows if isinstance(row, Grid)]
    assert len(texts) in (1, 2)
    assert len(grids) == 1
    return frame, texts, grids[0]


@pytest.mark.parametrize(
    ("ssid", "password", "security", "size"),
    [
        ("x", None, "nopass", 27),  # 19 bytes, the smallest payload possible: version 2
        ("Guest", "p" * 8, "WPA", 27),  # 31 bytes, version 2
        ("Guest", "p" * 9, "WPA", 27),  # 32 bytes, the most version 2 holds
        ("Guest", "p" * 10, "WPA", 31),  # 33 bytes, version 3
        ("s" * 10, "p" * 25, "WPA", 31),  # 53 bytes, the most version 3 holds
    ],
)
def test_the_grid_is_centred_in_the_right_half_for_each_size(
    ssid, password, security, size
):
    _, _, grid = _parts(WifiQrApp(ssid, password, security))
    assert len(grid.rows) == size
    assert len(grid.rows[0]) == size
    assert grid.x == 32 + (32 - size) // 2
    assert grid.y == (32 - size) // 2
    assert grid.x + size <= 64
    assert grid.y + size <= 32


def test_the_border_is_lit_and_the_dark_modules_are_unlit():
    _, _, grid = _parts(WifiQrApp("Guest", "secret123"))
    assert grid.colors == [None, "#ffffff"]
    assert set(grid.rows[0]) == {"1"}
    # The top-left finder pattern's outer ring is dark, so unlit (layer 0, not drawn).
    assert grid.rows[1][1:8] == "0000000"
    assert grid.rows[2][1:8] == "0111110"


def test_the_left_half_shows_the_name_then_the_password_in_the_small_font():
    _, (name, password), _ = _parts(WifiQrApp("Guest", "secret12"))
    assert (name.text, name.size, name.y) == ("Guest", "small", ROW1_Y + 1)
    assert (password.text, password.size, password.y) == (
        "secret12",
        "small",
        ROW2_Y + 1,
    )
    for row in (name, password):
        assert 0 <= row.x
        assert row.x + len(row.text) * 4 <= 32


def test_the_name_and_password_are_shown_as_configured_not_upper_cased():
    _, (name, password), _ = _parts(WifiQrApp("GuestNet", "SeCrEt-1"))
    assert (name.text, password.text) == ("GuestNet", "SeCrEt-1")


class _Clock:
    """Integer nanoseconds, as time.monotonic_ns, moved by hand."""

    def __init__(self):
        self.now = 100_000_000_000

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += round(seconds * 1e9)


def _with_clock(app):
    """Give the app's rows a clock the test moves, before they are first drawn."""
    clock = _Clock()
    for row in app.scroll_rows:
        row._clock = clock
    return clock


def test_a_long_name_and_password_start_with_their_first_8_characters_in_the_left_half():
    _, (name, password), _ = _parts(WifiQrApp("a-very-long-network", "a-long-password"))
    assert name.text == "a-very-l"
    assert password.text == "a-long-p"
    assert name.x == password.x == 0


def test_a_long_name_and_password_scroll_to_their_ends_without_leaving_the_left_half():
    app = WifiQrApp("a-very-long-network", "a-long-password")
    clock = _with_clock(app)
    seen = []
    for _ in range(100):
        _, (name, password), _ = _parts(app)
        for text in (name, password):
            assert text.x + len(text.text) * 4 <= 32
        seen.append((name.text, password.text))
        clock.advance(0.2)
    assert seen[-1][0] == "a-very-long-network"[-8:]
    assert seen[-1][1] == "a-long-password"[-8:]


def test_the_app_is_not_done_scrolling_until_its_long_text_has_been_shown():
    app = WifiQrApp("a-very-long-network", "a-long-password")
    clock = _with_clock(app)
    app.render(None)
    assert not app.scrolling_done()
    for _ in range(100):
        app.render(None)
        clock.advance(0.2)
    assert app.scrolling_done()


def test_an_open_network_has_a_name_row_and_no_password_row():
    _, texts, _ = _parts(WifiQrApp("Cafe", "ignored-pw", "nopass"))
    assert [row.text for row in texts] == ["Cafe"]


def test_there_is_no_icon_and_the_clock_stays():
    frame, _, _ = _parts(WifiQrApp("Guest", "secret123"))
    assert frame.icon is None
    assert frame.fullscreen is False


def test_short_text_gives_the_same_frame_on_each_render():
    app = WifiQrApp("Guest", "secret12")
    assert app.render(None) == app.render(None)
    assert (
        app.render(None).rows[-1] is app.render(None).rows[-1]
    )  # the code's Grid is built once


def test_the_app_has_content_and_short_text_is_done_scrolling_at_once():
    app = WifiQrApp("Guest", "secret12")
    assert app.has_content(None)
    app.render(None)
    assert app.scrolling_done()
    assert app.update(None, None) is None


def test_an_invalid_entry_stops_the_app_being_built():
    with pytest.raises(ValueError, match="password"):
        WifiQrApp("Guest", "short")
    with pytest.raises(ValueError, match="bytes"):
        WifiQrApp("s" * 20, "p" * 40)


def test_a_board_without_the_library_names_it(monkeypatch):
    monkeypatch.setitem(sys.modules, "adafruit_miniqr", None)
    with pytest.raises(ImportError, match="adafruit_miniqr"):
        WifiQrApp("Guest", "secret123")


def test_the_code_is_made_on_the_first_render_and_not_when_the_app_is_built(mocker):
    # Making the code recurses deeply, and the control API builds apps inside a request handler, where the
    # board's small Python stack cannot take it.
    made = mocker.patch("matrix_apps.apps.wifi_qr.qr_rows", wraps=qr_rows)
    app = WifiQrApp("Guest", "secret123")
    assert made.call_count == 0
    first = app.render(None)
    app.render(None)
    assert made.call_count == 1
    assert first.rows[-1].rows == qr_rows(wifi_payload("Guest", "secret123"))


@pytest.mark.parametrize(
    "error", [MemoryError(), RuntimeError("pystack exhausted"), IndexError("x"), ValueError("x"), TypeError("x")]
)
def test_a_code_that_cannot_be_made_is_left_out_and_logged_once_while_the_text_still_shows(mocker, capsys, error):
    # An exception out of render would stop the board's main loop, and the saved configuration would stop it again
    # on every reload, so the app shows the name and password without the code instead.
    mocker.patch("matrix_apps.apps.wifi_qr.qr_rows", side_effect=error)
    app = WifiQrApp("Guest", "secret12")
    first = app.render(None)
    second = app.render(None)
    assert not any(isinstance(command, Grid) for command in first.rows + second.rows)
    assert [command.text for command in first.rows if isinstance(command, Text)] == ["Guest", "secret12"]
    lines = [line for line in capsys.readouterr().out.splitlines() if "wifi_qr" in line]
    assert len(lines) == 1 and lines[0].endswith(f"wifi_qr: the code could not be made ({type(error).__name__})")


def test_the_compositor_lights_the_border_and_leaves_the_dark_modules_unlit(
    monkeypatch,
):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame = pytest.importorskip("pygame")
    from matrix_apps.simulator.compositor import LED_OFF, SimulatorCompositor

    scale = 4
    compositor = SimulatorCompositor(scale=scale)
    try:
        frame, _, grid = _parts(WifiQrApp("Guest", "secret123"))
        compositor.draw_frame([], frame, dot_count=1, active_dot_index=0)

        def pixel(col, row):
            return tuple(
                compositor.screen.get_at(
                    (col * scale + scale // 2, row * scale + scale // 2)
                )
            )[:3]

        assert pixel(grid.x, grid.y) == (255, 255, 255)  # the border
        assert (
            pixel(grid.x + 1, grid.y + 1) == LED_OFF
        )  # the finder pattern's dark corner
        assert pixel(grid.x + 2, grid.y + 2) == (
            255,
            255,
            255,
        )  # the ring inside it, light
    finally:
        pygame.display.quit()


@pytest.mark.parametrize("ssid", ["bad\ud800name"])
def test_an_ssid_that_cannot_be_encoded_is_a_value_error_that_does_not_echo_it(ssid):
    with pytest.raises(ValueError) as caught:
        wifi_payload(ssid, "longenough")
    assert str(caught.value) == "wifi_qr ssid contains characters that cannot be encoded"


def test_a_password_that_cannot_be_encoded_is_a_value_error_that_does_not_echo_it():
    with pytest.raises(ValueError) as caught:
        wifi_payload("Net", "secret-pass\ud800word")
    assert str(caught.value) == "wifi_qr ssid or password contains characters that cannot be encoded"
    assert "secret" not in str(caught.value)
