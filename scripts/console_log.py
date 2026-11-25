#!/usr/bin/env python3
"""Log the Matrix Portal's USB serial console to a file, one timestamped line at a time.

Run it in the background and tail the file, instead of keeping `screen` open:

    .venv/bin/python scripts/console_log.py /tmp/matrix-console.log &
    tail -F /tmp/matrix-console.log

The file rolls over at local midnight: the day that has just ended is kept as matrix-console.log.YYYY-MM-DD,
and only the last --keep days (default 5) are kept. Use `tail -F`, which follows the name and so carries on after
a roll; `tail -f` stays on the file that was renamed.

The board's console is plain text with terminal control codes mixed in. This strips the codes and keeps what
they say: the window title the board sets (its IP address and whether code.py is running, done or crashed) is
written as a "# status:" line whenever it changes. When the board resets or the cable is pulled, the script
writes a "-- disconnected --" line and reconnects by itself, so one run covers many resets and safe-mode
restarts. The port can be held by one program at a time, so do not open `screen` while this runs.

Log files are created readable by their owner only (mode 0600), and the script refuses to write through a symbolic
link at the log path. SIGTERM stops it the same way Ctrl-C does.

The log can hold anything the board prints, including URLs and error text, so keep it out of the repository.
"""

import argparse
import codecs
import glob
import logging
import logging.handlers
import os
import re
import signal
import sys
import time

import serial

DEFAULT_BAUD = 115200
DEFAULT_KEEP_DAYS = 5
PORT_PATTERNS = ("/dev/cu.usbmodem*", "/dev/ttyACM*")
RECONNECT_SECONDS = 1.0
# A line that has not finished by now (a prompt such as ">>> " never ends in a newline) is written as it is.
PARTIAL_LINE_SECONDS = 1.0

# "ESC ] 0 ; title BEL" or "ESC ] 0 ; title ESC \": the board sets the terminal's window title with it.
_TITLE = re.compile(r"\x1b\](?:0;)?(.*?)(?:\x07|\x1b\\)", re.DOTALL)
# Cursor and screen controls such as "ESC [ 2 K" (clear the line) and "ESC [ 0 G" (go to the first column).
_CONTROL = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_UNPRINTABLE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def find_port(patterns=PORT_PATTERNS):
    """Return the path of the first serial device matching a pattern, or None if none match.

    Patterns are tried in order. Within one pattern the matches are sorted as text and the first is returned, so
    when a build offers a second port for data, the console is the one that sorts first."""
    for pattern in patterns:
        matches = sorted(glob.glob(pattern))
        if matches:
            return matches[0]
    return None


def clean_line(raw):
    """Split a raw console line into (titles, text): the window titles it sets, and the text without control codes
    or trailing whitespace."""
    titles = _TITLE.findall(raw)
    text = _CONTROL.sub("", _TITLE.sub("", raw))
    return titles, _UNPRINTABLE.sub("", text).rstrip()


def _private_opener(path, flags):
    """Open a log file readable by its owner only (mode 0600), refusing a symbolic link at its name.

    Used as the opener of PrivateRotatingFileHandler. Raises OSError if path is a symbolic link or cannot be
    opened."""
    return os.open(path, flags | os.O_NOFOLLOW, 0o600)


class PrivateRotatingFileHandler(logging.handlers.TimedRotatingFileHandler):
    """A TimedRotatingFileHandler whose files, including each new one after a roll, are mode 0600: the console
    can print URLs, error text and, in a crash, anything the program held."""

    def _open(self):
        return open(
            self.baseFilename,
            self.mode,
            encoding=self.encoding,
            errors=self.errors,
            opener=_private_opener,
        )


def make_logger(path, keep_days=DEFAULT_KEEP_DAYS):
    """Return a logger that appends "date time message" lines to path, rolling the file over at local midnight.

    The old day's file becomes path.YYYY-MM-DD and rolled files beyond the last `keep_days` are deleted; a
    `keep_days` of 0 deletes none. Any handlers already on the logger for path are closed and replaced.

    A new file, and each file after a roll, is readable by its owner only; an existing file keeps its mode.
    Raises OSError if path is a symbolic link or cannot be opened.
    """
    handler = PrivateRotatingFileHandler(
        path, when="midnight", backupCount=keep_days, encoding="utf-8"
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(message)s", "%Y-%m-%d %H:%M:%S")
    )
    # One logger per file, so two files (or two tests) never share handlers.
    logger = logging.getLogger("console_log:%s" % path)
    logger.propagate = False
    logger.setLevel(logging.INFO)
    for old_handler in list(logger.handlers):
        logger.removeHandler(old_handler)
        old_handler.close()
    logger.addHandler(handler)
    return logger


class ConsoleLog:
    """Turns the bytes read from the console into lines, and hands each to `emit`.

    Feed it bytes as they arrive; it emits each complete line, and the window title when it changes. Call
    flush_partial() when no byte has arrived for a while to emit a line that has no newline yet.
    """

    def __init__(self, emit):
        """emit is called with the text of each line, including the "# status:" and "-- ... --" lines this class
        writes, e.g. a logger's info method, which adds the timestamp."""
        self._emit = emit
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self._pending = ""
        self._title = None

    def feed(self, data):
        """Decode bytes (a multi-byte character may be split across calls) and emit every finished line."""
        self._pending += self._decoder.decode(data)
        *lines, self._pending = self._pending.split("\n")
        for line in lines:
            self._line(line)

    def flush_partial(self):
        """Emit the unfinished line, if there is one, without waiting for its newline."""
        if self._pending:
            line, self._pending = self._pending, ""
            self._line(line)

    def end_session(self):
        """The connection is gone: emit any unfinished line, and forget a half-received character so it cannot
        corrupt the start of the next connection."""
        self.flush_partial()
        self._decoder.reset()

    def note(self, message):
        """Emit a line of the script's own, such as "-- disconnected --", to mark a break in the console."""
        self._emit("-- %s --" % message)

    def _line(self, raw):
        titles, text = clean_line(raw)
        for title in titles:
            if title != self._title:
                self._title = title
                self._emit("# status: %s" % title)
        if text:
            self._emit(text)


def run(
    log,
    port=None,
    baud=DEFAULT_BAUD,
    open_port=serial.Serial,
    sleep=time.sleep,
    clock=time.monotonic,
):
    """Read the console into `log` until interrupted, reconnecting whenever the board goes away. Returns 0.

    port is a device path, or None to look for one each time. The port is opened exclusively, so a second
    logger fails to open it instead of splitting the bytes with this one. Whenever no console is open (no board
    found, a failed open, or a disconnect), it waits RECONNECT_SECONDS before trying again; a problem is logged
    only when it changes. A KeyboardInterrupt (Ctrl-C, or SIGTERM via main) ends the loop and returns 0; other
    exceptions propagate. open_port, sleep and clock are for the tests.
    """
    last_problem = None
    try:
        while True:
            device = port or find_port()
            if device is None:
                problem = "no board found"
            else:
                try:
                    connection = open_port(device, baud, timeout=0.2, exclusive=True)
                except (serial.SerialException, OSError) as error:
                    problem = "cannot open %s: %s" % (device, error)
                else:
                    log.note("connected to %s" % device)
                    last_problem = None
                    try:
                        _read(log, connection, clock)
                    finally:
                        _close(connection)
                        log.end_session()
                    log.note("disconnected")
                    problem = None
            if problem is not None and problem != last_problem:
                log.note(problem)
                last_problem = problem
            sleep(RECONNECT_SECONDS)
    except KeyboardInterrupt:
        return 0


def _close(connection):
    """Close the connection; a device that has already vanished may refuse, which does not matter."""
    try:
        connection.close()
    except OSError:
        pass


def _read(log, connection, clock):
    """Feed the connection's bytes to `log` until a read fails, as it does when the board resets or is unplugged.

    Reads time out after 0.2 s (set in run). Once no byte has arrived for PARTIAL_LINE_SECONDS, the unfinished
    line is flushed, so a prompt is shown without its newline."""
    last_data = clock()
    while True:
        try:
            data = connection.read(4096)
        except OSError:  # serial.SerialException is one
            return
        if data:
            log.feed(data)
            last_data = clock()
        elif clock() - last_data >= PARTIAL_LINE_SECONDS:
            log.flush_partial()


def _stop(signum, frame):
    """Turn SIGTERM (what `kill` sends) into the same clean exit as Ctrl-C."""
    raise KeyboardInterrupt


def main(argv=None):
    """Parse the command line, then log the console until interrupted. Returns the exit status, 0.

    argv is the argument list without the program name, or None to use sys.argv. Invalid arguments make argparse
    print usage and exit with status 2. On return the previous SIGTERM handler is restored and the log file's
    handlers are closed.
    """
    parser = argparse.ArgumentParser(
        description="Log the Matrix Portal's USB console to a file with timestamps."
    )
    parser.add_argument(
        "logfile", help="file to append to; created if missing; rolls over daily"
    )
    parser.add_argument(
        "--port",
        help="serial device (default: the first /dev/cu.usbmodem* or /dev/ttyACM*)",
    )
    parser.add_argument(
        "--baud",
        type=int,
        default=DEFAULT_BAUD,
        help="baud rate (default: %(default)s)",
    )
    parser.add_argument(
        "--keep",
        type=int,
        default=DEFAULT_KEEP_DAYS,
        help="days of rolled-over logs to keep (default: %(default)s)",
    )
    args = parser.parse_args(argv)
    print(
        f"Logging to {args.logfile}, keeping {args.keep} days; press Ctrl-C to stop.",
        file=sys.stderr,
    )
    logger = make_logger(args.logfile, args.keep)
    previous = signal.signal(signal.SIGTERM, _stop)
    try:
        return run(ConsoleLog(logger.info), port=args.port, baud=args.baud)
    finally:
        signal.signal(signal.SIGTERM, previous)
        for handler in logger.handlers:
            handler.close()


if __name__ == "__main__":
    sys.exit(main())
