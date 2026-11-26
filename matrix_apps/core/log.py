import os
import time

# The control API serves the last LOG_CAPACITY lines, each cut to LOG_LINE_CHARS characters: about 20 KB.
LOG_CAPACITY = 100
LOG_LINE_CHARS = 200


class LogBuffer:
    """The last `capacity` log lines, each with a sequence number, for the control API to serve.

    Lines are numbered from 0 on every boot, so `boot`, a random identifier fixed for the life of the buffer,
    tells a client that the board restarted and its sequence numbers start again. Storage is a fixed-size list
    used as a ring, so the buffer never grows beyond `capacity` lines.
    """

    def __init__(self, capacity=LOG_CAPACITY, max_chars=LOG_LINE_CHARS):
        self.capacity = capacity
        self.max_chars = max_chars
        self.boot = "".join("%02x" % byte for byte in os.urandom(4))
        self._entries = [None] * capacity
        self._next = 0

    def append(self, uptime, text):
        """Store a line, cut to max_chars, with the next sequence number; the oldest line goes when full."""
        self._entries[self._next % self.capacity] = (self._next, uptime, text[: self.max_chars])
        self._next += 1

    def read(self, since=None, limit=None):
        """The lines a client asks for, as {"boot", "next", "dropped", "lines": [{"seq", "t", "text"}]}.

        Each line's `t` is the whole seconds since boot when it was logged, and `text` is cut to max_chars.
        With `since`, the lines numbered `since` and later; without it, the most recent `limit` lines. Either
        way at most `limit` lines come back, oldest first, and `limit` is held between 1 and the capacity (it
        defaults to the capacity). `next` is the number to pass as `since` to carry on without a gap or a
        repeat. `dropped` counts the lines numbered from `since` that left the buffer before the client asked,
        and is 0 without `since`. A `since` older than the oldest kept line starts at that line and reports the
        gap in `dropped`. A `since` beyond the newest line returns no lines and `next` set to the next line to
        be written, which brings a client that followed an earlier boot back into step.
        """
        limit = self.capacity if limit is None else max(1, min(limit, self.capacity))
        oldest = max(0, self._next - self.capacity)
        if since is None:
            start = max(oldest, self._next - limit)
            dropped = 0
        else:
            start = min(max(since, oldest), self._next)
            dropped = max(0, oldest - since)
        end = min(self._next, start + limit)
        lines = []
        for seq in range(start, end):
            number, uptime, text = self._entries[seq % self.capacity]
            lines.append({"seq": number, "t": uptime, "text": text})
        return {"boot": self.boot, "next": end, "dropped": dropped, "lines": lines}


# The buffer log() writes to and GET /v1/log reads from; it is created fresh on each boot.
BUFFER = LogBuffer()


def log(message):
    """Print one line to the serial console, prefixed with the whole seconds since boot, and keep it in BUFFER.

    CircuitPython sends print() to the serial console, so the line shows up in `screen`. `message` is converted
    with str() first. BUFFER keeps that text without the prefix, cut to LOG_LINE_CHARS, with the same uptime as `t`. The control API serves it,
    so the rule for the console holds for the API too.
    Never pass a URL: query strings carry API keys.
    """
    uptime = int(time.monotonic())
    text = str(message)
    # The console is the primary channel, so it is written first and never depends on the buffer.
    print("[%d] %s" % (uptime, text))
    BUFFER.append(uptime, text)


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
