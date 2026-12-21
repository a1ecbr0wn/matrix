"""Tests for core.network_start: waiting for Wi-Fi, an address and NTP at start-up, and saying what is wrong."""

import pytest

from matrix_apps.core import network_start
from matrix_apps.core.network_start import NO_INTERNET, NO_IP_ADDRESS, NO_WIFI, RETRY_SECONDS, NetworkStart


class Board:
    """The board's three actions, each run through a script of outcomes, and a record of what was shown and waited."""

    def __init__(self, joins=(None,), addresses=("10.1.2.230",), syncs=(None,)):
        self._joins = list(joins)
        self._addresses = list(addresses)
        self._syncs = list(syncs)
        self.calls = []
        self.shown = []
        self.waits = []

    @staticmethod
    def _next(script):
        # The last outcome repeats, so a script ends in the state the board stays in.
        outcome = script.pop(0) if len(script) > 1 else script[0]
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    def join(self):
        self.calls.append("join")
        self._next(self._joins)

    def address(self):
        self.calls.append("address")
        return self._next(self._addresses)

    def sync(self):
        self.calls.append("sync")
        self._next(self._syncs)

    def start(self):
        return NetworkStart(self.join, self.address, self.sync, self.shown.append, sleep=self.waits.append)


@pytest.fixture(autouse=True)
def logged(mocker):
    lines = []
    mocker.patch.object(network_start, "log", side_effect=lines.append)
    return lines


def test_a_board_that_comes_up_at_once_shows_nothing_and_waits_for_nothing():
    board = Board()
    board.start().run()
    assert board.calls == ["join", "address", "sync"]
    assert board.shown == []
    assert board.waits == []


def test_a_failed_join_says_no_wifi_and_tries_again_after_20_seconds():
    board = Board(joins=[ConnectionError("no network"), None])
    board.start().run()
    assert board.shown == [NO_WIFI]
    assert board.waits == [RETRY_SECONDS] == [20]
    assert board.calls == ["join", "join", "address", "sync"]


def test_a_missing_address_says_no_ip_address():
    board = Board(addresses=[None, "10.1.2.230"])
    board.start().run()
    assert board.shown == [NO_IP_ADDRESS]
    assert board.calls == ["join", "address", "join", "address", "sync"]


def test_a_failed_sync_says_no_internet_and_the_whole_attempt_is_made_again():
    board = Board(syncs=[OSError("timeout"), None])
    board.start().run()
    assert board.shown == [NO_INTERNET]
    assert board.calls == ["join", "address", "sync", "join", "address", "sync"]


def test_the_clock_is_not_synced_while_the_board_has_no_address():
    board = Board(addresses=[None, None, "10.1.2.230"])
    board.start().run()
    assert board.calls == ["join", "address", "join", "address", "join", "address", "sync"]


def test_the_message_follows_the_failure_as_the_board_gets_further():
    board = Board(
        joins=[ConnectionError("a"), None],
        addresses=[None, "10.1.2.230"],
        syncs=[OSError("b"), None],
    )
    board.start().run()
    assert board.shown == [NO_WIFI, NO_IP_ADDRESS, NO_INTERNET]
    assert board.waits == [RETRY_SECONDS] * 3


def test_it_keeps_trying_for_as_long_as_the_board_fails():
    board = Board(joins=[ConnectionError("a")] * 50 + [None])
    board.start().run()
    assert board.shown == [NO_WIFI] * 50
    assert board.waits == [RETRY_SECONDS] * 50


@pytest.mark.parametrize(
    "error", [ConnectionError("x"), OSError("x"), ValueError("x"), RuntimeError("x"), MemoryError(), TypeError("x")]
)
def test_a_failure_of_any_expected_kind_never_reaches_the_caller(error):
    board = Board(joins=[error, None], syncs=[error, None])
    board.start().run()
    assert board.shown == [NO_WIFI, NO_INTERNET]


def test_a_failure_of_an_unexpected_kind_is_not_hidden():
    board = Board(joins=[KeyError("bug")])
    with pytest.raises(KeyError):
        board.start().run()


def test_each_failed_attempt_logs_one_line_naming_the_stage_and_the_error(logged):
    board = Board(joins=[ConnectionError("no network"), None], syncs=[OSError("timeout"), None])
    board.start().run()
    assert len(logged) == 2
    assert "no wifi" in logged[0] and "ConnectionError" in logged[0] and "no network" in logged[0]
    assert "no internet" in logged[1] and "OSError" in logged[1] and "timeout" in logged[1]


def test_a_missing_address_logs_one_line_without_an_error(logged):
    board = Board(addresses=[None, "10.1.2.230"])
    board.start().run()
    assert len(logged) == 1
    assert "no ip address" in logged[0]


def test_nothing_is_logged_when_the_board_comes_up_at_once(logged):
    Board().start().run()
    assert logged == []
