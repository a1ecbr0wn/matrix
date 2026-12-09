import logging.handlers
import os
import re
import signal
import stat

import pytest
import serial

from scripts import console_log
from scripts.console_log import (
    ConsoleLog,
    _stop,
    clean_line,
    find_port,
    make_logger,
    run,
)


def _log():
    """A ConsoleLog and the list that collects the lines it emits."""
    lines = []
    return ConsoleLog(lines.append), lines


def test_a_line_is_written_with_a_timestamp():
    log, out = _log()
    log.feed(b"[44] render: 3.9 frames/s\r\n")
    assert out == ["[44] render: 3.9 frames/s"]


def test_a_line_split_across_reads_is_joined():
    log, out = _log()
    log.feed(b"[44] ren")
    assert out == []
    log.feed(b"der: ok\r\n[45] next\r\n")
    assert out == ["[44] render: ok", "[45] next"]


def test_a_multi_byte_character_split_across_reads_is_kept():
    log, out = _log()
    snake = "\U0001f40d".encode("utf-8")
    log.feed(b"a " + snake[:2])
    log.feed(snake[2:] + b" b\n")
    assert out == ["a \U0001f40d b"]


def test_invalid_bytes_do_not_stop_the_log():
    log, out = _log()
    log.feed(b"bad \xff byte\nnext\n")
    assert out == ["bad \ufffd byte", "next"]


def test_blank_lines_are_left_out():
    log, out = _log()
    log.feed(b"\r\n\r\nhello\r\n\r\n")
    assert out == ["hello"]


def test_terminal_controls_are_removed():
    titles, text = clean_line("\x1b[2K\x1b[0Gcode.py output:")
    assert (titles, text) == ([], "code.py output:")


def test_the_window_title_is_split_from_the_text():
    raw = "\x1b]0;\U0001f40d10.1.2.230 | BLE:Off | code.py | 10.3.1\x1b\\[744] display: brightness 0.50"
    titles, text = clean_line(raw)
    assert titles == ["\U0001f40d10.1.2.230 | BLE:Off | code.py | 10.3.1"]
    assert text == "[744] display: brightness 0.50"


def test_a_title_is_logged_as_a_status_line_only_when_it_changes():
    log, out = _log()
    title = b"\x1b]0;\xf0\x9f\x90\x8d10.1.2.230 | Done | 10.3.1\x1b\\"
    log.feed(title + b"Code done running.\r\n")
    log.feed(title + b"soft reboot\r\n")
    log.feed(b"\x1b]0;x | code.py | 10.3.1\x1b\\running\r\n")
    assert out == [
        "# status: \U0001f40d10.1.2.230 | Done | 10.3.1",
        "Code done running.",
        "soft reboot",
        "# status: x | code.py | 10.3.1",
        "running",
    ]


def test_the_safe_mode_notice_is_kept_whole():
    log, out = _log()
    log.feed(
        b"You are in safe mode because:\r\nCircuitPython core code crashed hard. Crikey!\r\n"
        b"Hard fault: memory access or instruction error.\r\n"
    )
    assert out == [
        "You are in safe mode because:",
        "CircuitPython core code crashed hard. Crikey!",
        "Hard fault: memory access or instruction error.",
    ]


def test_an_unfinished_line_is_written_on_request():
    log, out = _log()
    log.feed(b">>> ")
    assert out == []
    log.flush_partial()
    log.flush_partial()  # nothing left, nothing written
    assert out == [">>>"]


def test_a_note_marks_a_break():
    log, out = _log()
    log.note("disconnected")
    assert out == ["-- disconnected --"]


def test_find_port_takes_the_lowest_numbered_match(monkeypatch):
    found = {"/dev/cu.usbmodem*": ["/dev/cu.usbmodem2", "/dev/cu.usbmodem1"], "/dev/ttyACM*": ["/dev/ttyACM0"]}
    monkeypatch.setattr(console_log.glob, "glob", lambda pattern: found.get(pattern, []))
    assert find_port() == "/dev/cu.usbmodem1"
    found["/dev/cu.usbmodem*"] = []
    assert find_port() == "/dev/ttyACM0"
    found["/dev/ttyACM*"] = []
    assert find_port() is None


class FakeConnection:
    """Serves its chunks, then raises `ending` (default: Ctrl-C, which ends run())."""

    def __init__(self, chunks, ending=KeyboardInterrupt):
        self.chunks = list(chunks)
        self.ending = ending
        self.closed = False

    def read(self, size):
        if self.chunks:
            return self.chunks.pop(0)
        raise self.ending("end of the fake console")

    def close(self):
        self.closed = True


def test_run_logs_the_console_and_stops_on_ctrl_c():
    log, out = _log()
    connection = FakeConnection([b"hello\r\n", b"world\r\n"])
    assert run(log, port="/dev/fake", open_port=lambda *args, **kwargs: connection, sleep=lambda s: None) == 0
    assert out == [
        "-- connected to /dev/fake --",
        "hello",
        "world",
    ]


def test_run_reconnects_after_the_board_resets():
    log, out = _log()
    first = FakeConnection([b"before\r\n"], ending=serial.SerialException)
    second = FakeConnection([b"after\r\n"])
    connections = [first, second]
    assert run(log, port="/dev/fake", open_port=lambda *args, **kwargs: connections.pop(0), sleep=lambda s: None) == 0
    assert out == [
        "-- connected to /dev/fake --",
        "before",
        "-- disconnected --",
        "-- connected to /dev/fake --",
        "after",
    ]
    assert first.closed


def test_run_waits_for_a_busy_port_and_says_so_once():
    log, out = _log()
    calls = []

    def open_port(*args, **kwargs):
        calls.append(1)
        if len(calls) < 4:
            raise serial.SerialException("Resource busy")
        return FakeConnection([b"ok\r\n"])

    sleeps = []
    run(log, port="/dev/fake", open_port=open_port, sleep=sleeps.append)
    notes = out
    assert notes == ["-- cannot open /dev/fake: Resource busy --", "-- connected to /dev/fake --", "ok"]
    assert len(sleeps) == 3


def test_run_writes_an_unfinished_line_when_the_console_goes_quiet():
    log, out = _log()
    ticks = iter([0.0, 0.0, 5.0] + [5.0] * 20)

    class Quiet(FakeConnection):
        def read(self, size):
            if self.chunks:
                return self.chunks.pop(0)
            if self.ending is None:
                raise KeyboardInterrupt
            self.ending = None
            return b""

    connection = Quiet([b">>> "])
    run(log, port="/dev/fake", open_port=lambda *a, **k: connection, sleep=lambda s: None, clock=lambda: next(ticks))
    assert out[-1] == ">>>"


def test_the_logger_writes_a_timestamp_and_appends_to_an_existing_file(tmp_path):
    target = tmp_path / "console.log"
    target.write_text("earlier\n")
    logger = make_logger(str(target))
    logger.info("hello")
    for handler in logger.handlers:
        handler.close()
    lines = target.read_text().splitlines()
    assert lines[0] == "earlier"
    assert re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d hello", lines[1])


def test_the_logger_rolls_over_at_midnight_and_keeps_five_days_by_default(tmp_path):
    logger = make_logger(str(tmp_path / "console.log"))
    (handler,) = logger.handlers
    assert isinstance(handler, logging.handlers.TimedRotatingFileHandler)
    assert handler.when == "MIDNIGHT"
    assert handler.backupCount == 5
    assert handler.utc is False  # local midnight
    handler.close()


def test_a_rollover_renames_the_day_and_deletes_all_but_the_last_five(tmp_path):
    target = tmp_path / "console.log"
    for day in range(1, 9):  # eight old days
        (target.parent / f"console.log.2026-11-{day:02d}").write_text(f"day {day}\n")
    logger = make_logger(str(target), keep_days=5)
    logger.info("today")
    (handler,) = logger.handlers
    handler.doRollover()
    logger.info("tomorrow")
    handler.close()
    kept = sorted(path.name for path in tmp_path.iterdir() if path.name.startswith("console.log."))
    assert len(kept) == 5
    assert "console.log.2026-11-01" not in kept  # the oldest are gone
    assert "console.log.2026-11-08" in kept
    # The line logged before the roll is in the rolled file; the new file starts with the one after it.
    assert "tomorrow" in target.read_text()
    assert "today" not in target.read_text()


def test_main_appends_to_the_given_file_and_keeps_the_days_asked_for(tmp_path, monkeypatch):
    target = tmp_path / "console.log"
    target.write_text("earlier\n")
    kept = []
    real_make_logger = console_log.make_logger

    def spy(path, keep):
        kept.append(keep)
        return real_make_logger(path, keep)

    monkeypatch.setattr(console_log, "make_logger", spy)
    monkeypatch.setattr(
        console_log, "run", lambda log, port=None, baud=0: log.note("ran with %s at %d" % (port, baud)) or 0
    )
    assert console_log.main([str(target), "--port", "/dev/fake", "--baud", "9600", "--keep", "3"]) == 0
    assert kept == [3]
    text = target.read_text()
    assert text.startswith("earlier\n")
    assert "-- ran with /dev/fake at 9600 --" in text


def test_main_keeps_five_days_by_default(tmp_path, monkeypatch):
    kept = []
    real_make_logger = console_log.make_logger
    monkeypatch.setattr(
        console_log, "make_logger", lambda path, keep: kept.append(keep) or real_make_logger(path, keep)
    )
    monkeypatch.setattr(console_log, "run", lambda log, port=None, baud=0: 0)
    assert console_log.main([str(tmp_path / "console.log")]) == 0
    assert kept == [5]


def test_run_pauses_before_reconnecting_after_a_disconnect():
    log, _ = _log()
    connections = [FakeConnection([b"a\r\n"], ending=serial.SerialException), FakeConnection([b"b\r\n"])]
    sleeps = []
    run(log, port="/dev/fake", open_port=lambda *a, **k: connections.pop(0), sleep=sleeps.append)
    assert sleeps == [console_log.RECONNECT_SECONDS]  # once, between the two connections


def test_run_opens_the_port_exclusively():
    log, _ = _log()
    seen = {}

    def open_port(device, baud, **kwargs):
        seen.update(kwargs, device=device, baud=baud)
        return FakeConnection([])

    run(log, port="/dev/fake", baud=9600, open_port=open_port, sleep=lambda s: None)
    assert seen == {"device": "/dev/fake", "baud": 9600, "timeout": 0.2, "exclusive": True}


def test_run_survives_a_close_that_fails_on_a_vanished_device():
    log, out = _log()

    class Vanishing(FakeConnection):
        def close(self):
            raise OSError("device gone")

    connections = [Vanishing([b"a\r\n"], ending=serial.SerialException), FakeConnection([b"b\r\n"])]
    run(log, port="/dev/fake", open_port=lambda *a, **k: connections.pop(0), sleep=lambda s: None)
    assert [line for line in out if not line.startswith("--")] == ["a", "b"]


def test_an_os_error_mid_stream_is_a_disconnect():
    log, out = _log()
    connections = [FakeConnection([b"a\r\n"], ending=OSError), FakeConnection([])]
    run(log, port="/dev/fake", open_port=lambda *a, **k: connections.pop(0), sleep=lambda s: None)
    assert "-- disconnected --" in out


def test_ctrl_c_closes_the_connection_and_writes_the_unfinished_line():
    log, out = _log()
    connection = FakeConnection([b"no newline"])
    assert run(log, port="/dev/fake", open_port=lambda *a, **k: connection, sleep=lambda s: None) == 0
    assert connection.closed
    assert out == ["-- connected to /dev/fake --", "no newline"]


def test_a_half_received_character_does_not_leak_into_the_next_connection():
    log, out = _log()
    snake = "\U0001f40d".encode("utf-8")
    log.feed(b"x" + snake[:2])  # the cable is pulled in the middle of a character
    log.end_session()
    log.feed(b"after\n")
    assert out == ["x", "after"]


def test_sigterm_is_a_clean_exit_like_ctrl_c(tmp_path, monkeypatch):
    with pytest.raises(KeyboardInterrupt):
        _stop(signal.SIGTERM, None)
    before = signal.getsignal(signal.SIGTERM)
    monkeypatch.setattr(
        console_log, "run", lambda log, port=None, baud=0: signal.getsignal(signal.SIGTERM) is _stop and 0
    )
    assert console_log.main([str(tmp_path / "console.log")]) == 0
    assert signal.getsignal(signal.SIGTERM) == before


def _mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


def test_a_new_log_file_is_readable_by_its_owner_only(tmp_path):
    target = tmp_path / "console.log"
    logger = make_logger(str(target))
    logger.info("secret-looking line")
    logger.handlers[0].close()
    assert _mode(target) == 0o600


def test_the_file_started_after_a_rollover_is_private_too(tmp_path):
    target = tmp_path / "console.log"
    logger = make_logger(str(target))
    logger.info("day one")
    (handler,) = logger.handlers
    handler.doRollover()
    logger.info("day two")
    handler.close()
    assert _mode(target) == 0o600
    assert "day two" in target.read_text()


def test_an_existing_file_keeps_its_mode(tmp_path):
    target = tmp_path / "console.log"
    target.write_text("earlier\n")
    target.chmod(0o644)
    make_logger(str(target)).handlers[0].close()
    assert _mode(target) == 0o644


def test_a_symbolic_link_at_the_log_path_is_refused(tmp_path):
    victim = tmp_path / "victim.txt"
    victim.write_text("do not touch\n")
    link = tmp_path / "console.log"
    link.symlink_to(victim)
    with pytest.raises(OSError):
        make_logger(str(link))
    assert victim.read_text() == "do not touch\n"
