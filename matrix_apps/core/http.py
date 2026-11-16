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


def _host(url):
    """The lowercase host name of an http(s) URL, without any user info, port, path or query."""
    authority = url.split("://", 1)[-1].split("/", 1)[0].split("?", 1)[0]
    return authority.rsplit("@", 1)[-1].split(":", 1)[0].lower()


class HostSessions:
    """Routes get() to an adafruit_requests.Session chosen by the URL's host, for hosts that need their own SSL context.

    On the board a root certificate loaded into an SSL context replaces the built-in bundle for that context,
    so a host the bundle cannot verify gets a session whose context trusts only its root, and every other host
    keeps the default session. Hosts are matched exactly against the lowercase host name, so a subdomain of a
    listed host uses the default session. The apps call session.get(url) as before; get is the only method provided.
    """

    def __init__(self, default, by_host):
        """default is the session for every other host; by_host maps a lowercase host name to its session."""
        self._default = default
        self._by_host = by_host

    def get(self, url, **kwargs):
        """Like adafruit_requests.Session.get: forwards url and any keyword arguments (such as headers)."""
        return self._by_host.get(_host(url), self._default).get(url, **kwargs)
