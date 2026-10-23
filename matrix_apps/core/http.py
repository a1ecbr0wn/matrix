_UNRESERVED = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")


def _quote(text):
    """Percent-encode str(text) as UTF-8, leaving unreserved characters unescaped. Internal use only."""
    # CircuitPython has no urllib.parse, so percent-encode the UTF-8 bytes by hand.
    return "".join(chr(byte) if chr(byte) in _UNRESERVED else "%%%02X" % byte for byte in str(text).encode("utf-8"))


def build_url(base, params):
    """Append params to base as a query string, skipping None values.

    adafruit_requests.Session.get() has no params argument, so the query string
    has to be part of the URL passed to it.

    Values are converted with str(), so pass strings or ints; bools and floats
    render as Python's str() does (e.g. "True", "1.5"). base must not already
    contain a query string, since "?" is always appended. A value of None is
    omitted, but an empty string is kept: {"k": ""} gives "?k=".

    Query strings can carry API keys (app_key, appid, accessToken), so the
    returned URL must not be logged or printed.
    """
    pairs = ["%s=%s" % (_quote(key), _quote(value)) for key, value in params.items() if value is not None]
    return base + "?" + "&".join(pairs) if pairs else base
