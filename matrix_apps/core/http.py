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

    The library reports some lost connections with exceptions of its own that are not an OSError. They are raised as
    one here, so a caller handles a request that fails by catching OSError. Reading the answer can still raise others.
    """

    def __init__(self, default, by_host, network_errors=()):
        """default is the session for every other host; by_host maps a lowercase host name to its session;
        network_errors is a tuple of the exception types to raise as an OSError.
        """
        self._default = default
        self._by_host = by_host
        self._network_errors = network_errors

    def get(self, url, **kwargs):
        """Like adafruit_requests.Session.get: forwards url and any keyword arguments (such as headers).

        Raises OSError for any of the network errors, with the original type and message as its text.
        """
        try:
            return self._by_host.get(_host(url), self._default).get(url, **kwargs)
        except self._network_errors as error:
            raise OSError("%s: %s" % (type(error).__name__, error)) from error
