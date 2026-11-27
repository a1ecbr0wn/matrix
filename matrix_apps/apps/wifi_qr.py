from ..core.draw_commands import AppFrame, Grid
from ..core.layout import MATRIX_HEIGHT, MATRIX_WIDTH, ROW1_Y, ROW2_Y
from ..core.log import log
from ..core.marquee import ScrollingRow
from .base import App

# The most bytes that fit a version 3 code (29 modules, the largest that fits the panel's height) at
# error correction level L, in 8-bit mode.
MAX_PAYLOAD_BYTES = 53

# (version, bytes it holds at level L in 8-bit mode) for the versions that fit the panel's 32 pixels: 21, 25
# and 29 modules a side, plus a one-module border each side.
_VERSIONS = ((1, 17), (2, 32), (3, 53))

_MAX_SSID_BYTES = 32
_MIN_PASSWORD_CHARS = 8
_MAX_PASSWORD_CHARS = 63
_SECURITIES = ("WPA", "nopass")
_SPECIAL_CHARS = '\\;,":'
# What making the code can raise besides a bad payload: running out of memory or of the Python stack, or a failure
# inside the library.
_CODE_ERRORS = (MemoryError, RuntimeError, ValueError, TypeError, IndexError)


def _too_long(length):
    """The ValueError for a payload of `length` bytes, which is over MAX_PAYLOAD_BYTES."""
    return ValueError(
        "wifi_qr payload is %d bytes; the most that fits the panel is %d"
        % (length, MAX_PAYLOAD_BYTES)
    )


def _escape(text):
    """text with a backslash in front of each character the WiFi payload format treats as special."""
    return "".join("\\" + char if char in _SPECIAL_CHARS else char for char in text)


def wifi_payload(ssid, password, security="WPA", hidden=False):
    """The WiFi join payload that a phone camera reads, as UTF-8 bytes: WIFI:T:<security>;S:<ssid>;P:<password>;;

    The password part is left out for security "nopass" (any password is ignored), and H:true; is added
    for a hidden network. The ssid limit is in UTF-8 bytes, the password limit is in characters, and the
    payload length, which includes the escaping backslashes, is in bytes. Raises ValueError, naming the
    problem, for a missing, non-string, empty or over-32-byte ssid, an unknown security, a WPA password that
    is not 8 to 63 characters, a hidden value that is not a bool, text that cannot be encoded as UTF-8 (the
    message never quotes it), or a payload over MAX_PAYLOAD_BYTES (the message gives its length and the limit).
    """
    if not isinstance(ssid, str) or not ssid:
        raise ValueError("wifi_qr needs an 'ssid'")
    try:
        ssid_bytes = ssid.encode("utf-8")
    except UnicodeError:  # a lone surrogate; the error's own text would quote the character
        raise ValueError("wifi_qr ssid contains characters that cannot be encoded")
    if len(ssid_bytes) > _MAX_SSID_BYTES:
        raise ValueError("wifi_qr ssid is longer than %d bytes" % _MAX_SSID_BYTES)
    if security not in _SECURITIES:
        raise ValueError(
            "wifi_qr security must be one of %s, not %r"
            % (", ".join(_SECURITIES), security)
        )
    if not isinstance(hidden, bool):
        raise ValueError("wifi_qr hidden must be true or false, not %r" % (hidden,))
    parts = ["WIFI:T:%s;S:%s;" % (security, _escape(ssid))]
    if security == "WPA":
        if (
            not isinstance(password, str)
            or not _MIN_PASSWORD_CHARS <= len(password) <= _MAX_PASSWORD_CHARS
        ):
            raise ValueError(
                "wifi_qr password must be %d to %d characters for WPA"
                % (_MIN_PASSWORD_CHARS, _MAX_PASSWORD_CHARS)
            )
        parts.append("P:%s;" % _escape(password))
    if hidden:
        parts.append("H:true;")
    parts.append(";")
    try:
        payload = "".join(parts).encode("utf-8")
    except UnicodeError:  # a lone surrogate; the error's own text would quote part of the password
        raise ValueError("wifi_qr ssid or password contains characters that cannot be encoded")
    if len(payload) > MAX_PAYLOAD_BYTES:
        raise _too_long(len(payload))
    return payload


def qr_rows(payload):
    """The QR code for payload (bytes) as a list of row strings, where "0" is a dark module and "1" a light one.

    The code is the smallest of versions 1 to 3 that holds the payload, at error correction level L, with a
    one-module light border all round. The list has 23, 27 or 31 rows, each of the same length. The version
    is chosen here rather than by the library, whose own choice can be one or two bytes too small. Raises
    ValueError if the payload is over MAX_PAYLOAD_BYTES, and ImportError if adafruit_miniqr is not installed.
    adafruit_miniqr is imported here, so only making a code needs it.
    """
    for version, capacity in _VERSIONS:
        if len(payload) <= capacity:
            break
    else:
        raise _too_long(len(payload))
    from adafruit_miniqr import L, QRCode

    code = QRCode(qr_type=version, error_correct=L)
    code.add_data(payload)
    code.make()
    modules = code.matrix
    size = modules.width
    border = "1" * (size + 2)
    return (
        [border]
        + [
            "1"
            + "".join("0" if modules[row, col] else "1" for col in range(size))
            + "1"
            for row in range(size)
        ]
        + [border]
    )


# The code sits in the right half of the panel; the left half keeps the clock and the two text rows.
_HALF_WIDTH = MATRIX_WIDTH // 2
_LIGHT = "#ffffff"


class WifiQrApp(App):
    """A QR code on the right of the panel that a phone camera reads to join a WiFi network.

    Dark modules are left unlit and the light modules and a one-module border are white, one pixel per module.
    On the left it shows the network's name and, for WPA, its password as text in the small font, so a guest can
    type them if the camera cannot read the code. Text too wide for the left half scrolls. The app needs no network
    and no key. The code is made once, on the first render, and drawn unchanged on every frame. If it cannot be
    made, a failure is logged once and the code is left out; the name and password still show.
    """

    dot_color = "#3cff5a"

    def __init__(self, ssid, password, security="WPA", hidden=False):
        """Set up the code for a network; the code itself is made on the first render.

        ssid is up to 32 UTF-8 bytes, password is 8 to 63 characters (needed for WPA, ignored for nopass), security is
        "WPA" or "nopass", and hidden is a bool.

        Raises ValueError for an invalid entry or one too long for the panel (see wifi_payload), and ImportError
        if the adafruit_miniqr library is not installed.
        """
        self.name = "wifi_qr"
        self._payload = wifi_payload(ssid, password, security, hidden)
        # Fails here, as it would when the code is made, if the library is missing; the code itself is made on first
        # use, since making it recurses deeper than the board's Python stack allows inside a request handler.
        from adafruit_miniqr import QRCode  # noqa: F401

        self._grid = None
        # Set when the code could not be made, so that it is not tried, or logged, on every frame.
        self._code_failed = False
        # The name, then (for WPA) the password, as typed. Each is a row that scrolls a character at a time
        # inside the left half when it is wider than that, so it never runs behind the code.
        self._rows = [(self._label_row(ROW1_Y + 1, "#3cff5a"), ssid)]
        if security == "WPA":
            self._rows.append((self._label_row(ROW2_Y + 1, "#a0a0a0"), password))
        self.scroll_rows = tuple(row for row, _ in self._rows)

    @staticmethod
    def _label_row(y, color):
        """A small-font row confined to the left half of the panel."""
        return ScrollingRow(
            y, color=color, size="small", width=_HALF_WIDTH, windowed=True
        )

    def update(self, now, session):
        """Nothing to fetch: the code is fixed by the configuration."""

    def _code_grid(self):
        """The Grid of the code, made on the first call and kept, or None when it could not be made.

        A failure (see _CODE_ERRORS) is logged once, as `wifi_qr: the code could not be made (<error type>)`, and
        the call then returns None without trying again, so the app still shows the name and password.
        """
        if self._grid is None and not self._code_failed:
            try:
                rows = qr_rows(self._payload)
            except _CODE_ERRORS as error:
                self._code_failed = True
                log(f"wifi_qr: the code could not be made ({type(error).__name__})")
                return None
            size = len(rows)
            self._grid = Grid(
                x=_HALF_WIDTH + (_HALF_WIDTH - size) // 2,
                y=(MATRIX_HEIGHT - size) // 2,
                rows=rows,
                colors=[None, _LIGHT],
            )
        return self._grid

    def render(self, now):
        """The name and (for WPA) the password on the left, the code on the right.

        Text that does not fit beside the code scrolls (see ScrollingRow); the code is the same Grid on every
        call, and is left out when it could not be made (see _code_grid). now is not used.
        """
        grid = self._code_grid()
        return AppFrame(
            icon=None,
            rows=[row.render(text) for row, text in self._rows] + ([grid] if grid is not None else []),
        )
