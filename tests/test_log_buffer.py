import pytest

from matrix_apps.core import log
from matrix_apps.core.log import LOG_CAPACITY, LOG_LINE_CHARS, FetchReport, LogBuffer


def _filled(count, capacity=LOG_CAPACITY):
    buffer = LogBuffer(capacity=capacity)
    for n in range(count):
        buffer.append(n * 10, "line %d" % n)
    return buffer


def _seqs(answer):
    return [line["seq"] for line in answer["lines"]]


def test_an_empty_buffer_answers_with_no_lines_and_next_zero():
    answer = LogBuffer().read()
    assert (answer["lines"], answer["next"], answer["dropped"]) == ([], 0, 0)


def test_lines_are_numbered_from_zero_with_their_uptime_and_text():
    answer = _filled(2).read()
    assert answer["lines"] == [
        {"seq": 0, "t": 0, "text": "line 0"},
        {"seq": 1, "t": 10, "text": "line 1"},
    ]
    assert answer["next"] == 2


def test_since_returns_the_lines_from_that_number_onwards():
    answer = _filled(5).read(since=3)
    assert _seqs(answer) == [3, 4]
    assert answer["next"] == 5


def test_asking_again_from_next_returns_only_what_is_new():
    buffer = _filled(3)
    next_seq = buffer.read()["next"]
    assert buffer.read(since=next_seq)["lines"] == []
    buffer.append(99, "new")
    assert buffer.read(since=next_seq)["lines"] == [{"seq": 3, "t": 99, "text": "new"}]


def test_without_since_the_last_limit_lines_are_returned_oldest_first():
    answer = _filled(10).read(limit=3)
    assert _seqs(answer) == [7, 8, 9]
    assert answer["next"] == 10
    assert answer["dropped"] == 0


def test_without_since_or_limit_everything_held_is_returned():
    assert _seqs(_filled(5).read()) == [0, 1, 2, 3, 4]


def test_limit_cuts_from_since_and_next_carries_on_without_a_gap():
    buffer = _filled(6)
    first = buffer.read(since=0, limit=2)
    assert _seqs(first) == [0, 1] and first["next"] == 2
    second = buffer.read(since=first["next"], limit=2)
    assert _seqs(second) == [2, 3] and second["next"] == 4


def test_a_limit_above_the_capacity_is_cut_to_it_and_below_one_is_one():
    buffer = _filled(10, capacity=4)
    assert len(buffer.read(limit=1000)["lines"]) == 4
    assert _seqs(buffer.read(since=0, limit=0)) == [6]


def test_once_full_the_oldest_lines_are_overwritten_and_counted_as_dropped():
    answer = _filled(5, capacity=3).read(since=0)
    assert _seqs(answer) == [2, 3, 4]
    assert answer["dropped"] == 2
    assert answer["next"] == 5


def test_nothing_is_dropped_when_the_client_is_up_to_date_on_a_full_buffer():
    buffer = _filled(5, capacity=3)
    answer = buffer.read(since=2)
    assert _seqs(answer) == [2, 3, 4] and answer["dropped"] == 0


def test_since_beyond_the_end_returns_nothing_and_resynchronises_next():
    # A client that followed an earlier boot may hold a number the new buffer has not reached.
    answer = _filled(3).read(since=500)
    assert (answer["lines"], answer["next"], answer["dropped"]) == ([], 3, 0)


def test_a_long_line_is_cut_to_the_line_limit():
    buffer = LogBuffer()
    buffer.append(0, "x" * (LOG_LINE_CHARS + 50))
    assert buffer.read()["lines"][0]["text"] == "x" * LOG_LINE_CHARS


def test_each_buffer_has_its_own_stable_boot_identifier():
    first, second = LogBuffer(), LogBuffer()
    assert first.boot == first.read()["boot"]
    assert first.boot != second.boot
    assert len(first.boot) == 8


def test_log_adds_the_line_to_the_buffer_as_well_as_printing_it(capsys, mocker):
    buffer = LogBuffer()
    mocker.patch.object(log, "BUFFER", buffer)
    mocker.patch.object(log.time, "monotonic", return_value=12.7)
    log.log("wifi: connected")
    assert buffer.read()["lines"] == [{"seq": 0, "t": 12, "text": "wifi: connected"}]
    assert capsys.readouterr().out == "[12] wifi: connected\n"


def test_a_fetch_report_reaches_the_buffer_with_a_url_redacted(mocker):
    buffer = LogBuffer()
    mocker.patch.object(log, "BUFFER", buffer)
    error = OSError("Request to https://api.example.com/x?appid=SECRET-KEY failed")
    FetchReport("weather").report_error(error)
    (line,) = buffer.read()["lines"]
    assert line["text"] == "weather: OSError: Request to <url> failed"
    assert "SECRET-KEY" not in line["text"]


def test_limit_on_a_wrapped_buffer_reports_the_gap_once_and_then_carries_on():
    buffer = _filled(5, capacity=3)  # holds 2, 3, 4
    first = buffer.read(since=0, limit=1)
    assert (_seqs(first), first["dropped"], first["next"]) == ([2], 2, 3)
    second = buffer.read(since=first["next"], limit=1)
    assert (_seqs(second), second["dropped"], second["next"]) == ([3], 0, 4)


def test_a_since_one_before_the_oldest_line_drops_exactly_one():
    answer = _filled(5, capacity=3).read(since=1)
    assert (_seqs(answer), answer["dropped"]) == ([2, 3, 4], 1)


def test_since_at_and_just_beyond_next_on_a_full_buffer_return_nothing():
    buffer = _filled(5, capacity=3)
    for since in (5, 6):
        answer = buffer.read(since=since)
        assert (answer["lines"], answer["next"], answer["dropped"]) == ([], 5, 0)


def test_limit_one_without_since_on_a_wrapped_buffer_is_the_newest_line():
    assert _seqs(_filled(5, capacity=3).read(limit=1)) == [4]


@pytest.mark.parametrize("message", [5, None, ValueError("bad"), 3.5])
def test_log_accepts_a_message_that_is_not_a_string(capsys, mocker, message):
    buffer = LogBuffer()
    mocker.patch.object(log, "BUFFER", buffer)
    log.log(message)
    assert capsys.readouterr().out.endswith("%s\n" % (message,))
    assert buffer.read()["lines"][0]["text"] == str(message)


def test_the_console_line_is_printed_even_if_the_buffer_fails(capsys, mocker):
    class Broken:
        def append(self, uptime, text):
            raise MemoryError

    mocker.patch.object(log, "BUFFER", Broken())
    with pytest.raises(MemoryError):
        log.log("still printed")
    assert "still printed" in capsys.readouterr().out


@pytest.mark.parametrize("capacity", [1, 2])
def test_a_tiny_buffer_still_wraps_correctly(capacity):
    buffer = _filled(5, capacity=capacity)
    assert _seqs(buffer.read()) == list(range(5 - capacity, 5))
