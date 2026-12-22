"""Tests for core.app_updates: one app's failure stops neither the board nor the other apps."""

from datetime import datetime, timedelta, timezone

import pytest

from matrix_apps.core.app_faults import RETRY
from matrix_apps.core.app_updates import AppUpdates

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
SESSION = object()


class FakeApp:
    def __init__(self, name, error=None):
        self.config_name = name
        self.error = error
        self.calls = []

    def update(self, now, session):
        self.calls.append((now, session))
        if self.error is not None:
            raise self.error


@pytest.fixture
def log(mocker):
    return mocker.patch("matrix_apps.core.log.log")


def test_every_app_is_updated_with_the_time_and_the_session(log):
    apps = [FakeApp("a"), FakeApp("b")]
    AppUpdates(apps).run(NOW, SESSION)
    assert [app.calls for app in apps] == [[(NOW, SESSION)], [(NOW, SESSION)]]
    log.assert_not_called()


@pytest.mark.parametrize(
    "error",
    [
        OSError("no route"),
        RuntimeError("no data from socket"),
        ValueError("bad"),
        KeyError("key"),
        IndexError("index"),
        TypeError("type"),
        AttributeError("attribute"),
        MemoryError(),
        OverflowError("big"),
        ZeroDivisionError("zero"),
    ],
)
def test_an_app_that_raises_is_logged_and_the_apps_after_it_still_update(error, log):
    after = FakeApp("after")
    AppUpdates([FakeApp("broken", error), after]).run(NOW, SESSION)
    assert len(after.calls) == 1
    (message,) = log.call_args.args
    assert "broken" in message
    assert type(error).__name__ in message


def test_an_app_that_raised_is_left_alone_until_the_retry_is_up_then_tried_again(log):
    broken = FakeApp("broken", OSError("no route"))
    updates = AppUpdates([broken])
    updates.run(NOW, SESSION)
    updates.run(NOW + RETRY - timedelta(seconds=1), SESSION)
    assert len(broken.calls) == 1
    updates.run(NOW + RETRY, SESSION)
    assert len(broken.calls) == 2
    log.assert_called_once()  # the same failure is one line


def test_an_app_that_recovers_updates_on_every_pass_again(log):
    app = FakeApp("app", OSError("no route"))
    updates = AppUpdates([app])
    updates.run(NOW, SESSION)
    app.error = None
    for seconds in range(3):
        updates.run(NOW + RETRY + timedelta(seconds=seconds), SESSION)
    assert len(app.calls) == 4


def test_a_pass_that_does_nothing_between_two_failures_is_not_taken_for_a_recovery(log):
    # The apps note the time of a fetch before they make it, so the pass after a failure returns without fetching.
    app = FakeApp("app", TypeError("bad"))
    updates = AppUpdates([app])
    updates.run(NOW, SESSION)
    app.error = None
    updates.run(NOW + RETRY, SESSION)
    app.error = TypeError("bad")
    updates.run(NOW + 2 * RETRY, SESSION)
    log.assert_called_once()


def test_an_exception_that_asks_the_program_to_stop_is_not_swallowed():
    with pytest.raises(KeyboardInterrupt):
        AppUpdates([FakeApp("app", KeyboardInterrupt())]).run(NOW, SESSION)
