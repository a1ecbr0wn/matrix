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


def throw_away(response, nbytes):
    """Read and drop `nbytes` of an answer: a replacement for adafruit_requests.Response._throw_away.

    The library's own version (4.1.18 and before) loops for ever when the server closes the connection between two
    chunks, as a closed socket keeps giving 0 bytes, and that freezes the board. This one raises OSError.
    """
    nbytes -= response._read_from_buffer(nbytes=nbytes)
    buffer = response._receive_buffer
    while nbytes > 0:
        read = response._recv_into(buffer, min(nbytes, len(buffer)))
        if read == 0:
            raise OSError("connection closed in the middle of the answer")
        nbytes -= read


class HostSessions:
    """Routes get() to an adafruit_requests.Session chosen by the URL's host, for hosts that need their own SSL context.

    On the board a root certificate loaded into an SSL context replaces the built-in bundle for that context,
    so a host the bundle cannot verify gets a session whose context trusts only its root, and every other host
    keeps the default session. Hosts are matched exactly against the lowercase host name, so a subdomain of a
    listed host uses the default session. The apps call session.get(url) as before.

    The library reports some lost connections with exceptions of its own that are not an OSError. They are raised as
    one here, so a caller handles a request that fails by catching OSError. Reading the answer can still raise others.

    It also leaves the socket of some failed requests open, a timeout while it reads the headers for one, and then
    refuses every later request to that host. So when get() fails every socket is closed, and the next request to
    each host connects again. A caller must therefore close each response before the next get(): one left open
    across a failure would block its session.

    After a request that worked the library keeps the socket open for the next one to that host, even when the server
    has closed its end. The board has 8 sockets in all, and with none free it refuses every request to the control API,
    so the main loop calls close_idle() after each round of updates.
    """

    def __init__(self, default, by_host, network_errors=(), close_sockets=lambda: None, count_sockets=lambda: 0):
        """default is the session for every other host; by_host maps a lowercase host name to its session;
        network_errors is a tuple of the exception types to raise as an OSError; close_sockets closes every socket the
        sessions hold, and is called after any failed request and by close_idle(); count_sockets returns how many they
        hold.
        """
        self._default = default
        self._by_host = by_host
        self._network_errors = network_errors
        self._close_sockets = close_sockets
        self._count_sockets = count_sockets
        self._used = False
        self._peak = 0
        self._recent_peak = 0

    def get(self, url, **kwargs):
        """Like adafruit_requests.Session.get: forwards url and any keyword arguments (such as headers).

        Raises OSError for any of the network errors, with the original type and message as its text.
        A failure of any kind also closes every socket the sessions hold.
        """
        self._used = True
        try:
            response = None
            try:
                response = self._by_host.get(_host(url), self._default).get(url, **kwargs)
            finally:
                self._note_sockets()
                if response is None:
                    self._close_sockets()
            return response
        except self._network_errors as error:
            raise OSError("%s: %s" % (type(error).__name__, error)) from error

    def close_idle(self):
        """Close every socket the sessions hold, if there has been a request since the last call.

        Call it only when every response has been closed.
        """
        if self._used:
            self._used = False
            self._close_sockets()

    def _note_sockets(self):
        """Raise the peaks to the number of sockets held now, when that is higher."""
        held = self._count_sockets()
        self._peak = max(self._peak, held)
        self._recent_peak = max(self._recent_peak, held)

    def connections(self):
        """{"open", "peak"}: the outgoing sockets held now, and the most held after any request since the start."""
        return {"open": self._count_sockets(), "peak": self._peak}

    def take_recent_peak(self):
        """The most sockets held after any request since the last call of this method, which starts the count again."""
        peak = self._recent_peak
        self._recent_peak = 0
        return peak
