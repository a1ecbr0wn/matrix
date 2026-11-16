import time


def log(message):
    """Print one line to the serial console, prefixed with the whole seconds since boot.

    CircuitPython sends print() to the serial console, so the line shows up in `screen`.
    Never pass a URL: query strings carry API keys.
    """
    print("[%d] %s" % (int(time.monotonic()), message))


class FetchReport:
    """Logs what an app's data fetches do, once per change instead of once per poll.

    One per app instance, so the console shows the first failure, a different failure and the
    recovery, but not the same failure again on every poll.
    """

    def __init__(self, name):
        self.name = name
        self._last = None

    def report(self, outcome):
        """Log "<name>: <outcome>" unless outcome is the same as the one reported last."""
        if outcome != self._last:
            self._last = outcome
            log("%s: %s" % (self.name, outcome))

    def report_error(self, error):
        """Report an exception as its type and message, or just its type when it has no message.

        Library errors can quote the request, and the query string carries the API key, so any
        whitespace-separated word containing "://" is replaced with "<url>".
        """
        detail = " ".join("<url>" if "://" in word else word for word in str(error).split())
        name = type(error).__name__
        self.report("%s: %s" % (name, detail) if detail else name)
