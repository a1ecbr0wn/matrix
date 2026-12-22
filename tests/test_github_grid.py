from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from itertools import pairwise

import pytest

from matrix_apps.apps.github_grid import SHADES, GithubGridApp
from matrix_apps.core.draw_commands import AppFrame, Grid, Icon, Text

NOW = datetime(2025, 11, 17, 9, 0, 0, tzinfo=dt_timezone.utc)
URL = "https://github.com/users/octocat/contributions"
GITHUB_ICON = Icon(x=8, y=0, name="github", color="#e6edf3")
NO_DATA_FRAME = AppFrame(icon=GITHUB_ICON, rows=[Text(x=4, y=16, text="NO GITHUB DATA", color="#a0a0a0", size="small")])


def _level(row, col):
    return (row + col) % 5


def _page(level=_level):
    cells = [
        '<td data-date="2025-01-01" id="contribution-day-component-%d-%d" data-level="%d"></td>'
        % (row, col, level(row, col))
        for row in range(7)
        for col in range(53)
    ]
    return "<table>" + "".join(cells) + "</table>"


class FakeResponse:
    def __init__(self, body, status_code=200):
        self._body = body.encode("utf-8")
        self.status_code = status_code
        self.chunk_sizes = []
        self.closed = False

    def iter_content(self, chunk_size=1):
        self.chunk_sizes.append(chunk_size)
        for start in range(0, len(self._body), chunk_size):
            yield self._body[start : start + chunk_size]

    def close(self):
        self.closed = True


class FakeSession:
    def __init__(self, *responses):
        self._responses = list(responses)
        self.calls = []
        self.served = []

    # Same signature as adafruit_requests.Session.get: no params argument.
    def get(self, url):
        self.calls.append(url)
        response = self._responses.pop(0)
        if isinstance(response, Exception):
            raise response
        self.served.append(response)
        return response


def _expected_rows(weeks, size, level=_level):
    rows = []
    for row in range(7):
        line = "".join(str(level(row, col) + 1) * size for col in range(53 - weeks, 53))
        rows.extend([line] * size)
    return rows


def _fetched(mode="strip", username="octocat"):
    app = GithubGridApp(username, mode)
    app.update(NOW, FakeSession(FakeResponse(_page())))
    return app


def test_the_app_is_named_for_the_user():
    assert GithubGridApp("octocat").name == "github_grid_octocat"


def test_the_mode_defaults_to_strip():
    assert GithubGridApp("octocat").mode == "strip"


@pytest.mark.parametrize("username", ["octocat", "Octo-Cat-2", "a", "0"])
def test_usernames_of_letters_digits_and_hyphens_are_accepted(username):
    assert GithubGridApp(username).username == username


@pytest.mark.parametrize("username", ["", "octo cat", "octo_cat", "octo/cat", "octo.cat", "café", "a?b=c", None])
def test_an_invalid_username_is_an_error(username):
    with pytest.raises(ValueError):
        GithubGridApp(username)


@pytest.mark.parametrize("mode", ["tiny", "", "STRIP", None])
def test_an_unknown_mode_is_an_error(mode):
    with pytest.raises(ValueError):
        GithubGridApp("octocat", mode)


def test_update_fetches_the_users_contributions_page():
    session = FakeSession(FakeResponse(_page()))
    GithubGridApp("octocat").update(NOW, session)
    assert session.calls == [URL]


def test_the_page_is_read_in_chunks_and_the_response_closed():
    session = FakeSession(FakeResponse(_page()))
    GithubGridApp("octocat").update(NOW, session)
    (response,) = session.served
    assert response.chunk_sizes and 1 < response.chunk_sizes[0] <= 4096
    assert response.closed


def test_update_with_no_session_fetches_nothing():
    app = GithubGridApp("octocat")
    app.update(NOW, session=None)
    assert app.render(NOW) == NO_DATA_FRAME


@pytest.mark.parametrize("mode", ["strip", "full"])
def test_before_any_data_the_icon_and_marquee_show_in_either_mode(mode):
    assert GithubGridApp("octocat", mode).render(NOW) == NO_DATA_FRAME


def test_the_grid_is_fetched_again_after_an_hour_and_not_before():
    session = FakeSession(FakeResponse(_page()), FakeResponse(_page()))
    app = GithubGridApp("octocat")
    app.update(NOW, session)
    app.update(NOW + timedelta(minutes=59), session)
    assert len(session.calls) == 1
    app.update(NOW + timedelta(hours=1), session)
    assert len(session.calls) == 2


def test_a_page_cut_off_partway_keeps_the_last_grid_and_is_retried_after_five_minutes():
    changed = _page(lambda row, col: 4)
    session = FakeSession(FakeResponse(_page()), FakeResponse(changed[: len(changed) // 2]), FakeResponse(changed))
    app = GithubGridApp("octocat")
    app.update(NOW, session)
    before = app.render(NOW)
    app.update(NOW + timedelta(hours=1), session)
    assert app.render(NOW) == before
    app.update(NOW + timedelta(hours=1, minutes=5), session)
    assert app.render(NOW) != before


def test_a_failed_fetch_is_retried_after_five_minutes_and_not_before():
    session = FakeSession(FakeResponse("", status_code=500), FakeResponse(_page()))
    app = GithubGridApp("octocat")
    app.update(NOW, session)
    app.update(NOW + timedelta(minutes=4, seconds=59), session)
    assert len(session.calls) == 1
    app.update(NOW + timedelta(minutes=5), session)
    assert len(session.calls) == 2
    assert app.render(NOW) != NO_DATA_FRAME


def test_a_retry_that_succeeds_waits_an_hour_for_the_next_fetch():
    session = FakeSession(FakeResponse("", status_code=500), FakeResponse(_page()), FakeResponse(_page()))
    app = GithubGridApp("octocat")
    app.update(NOW, session)
    app.update(NOW + timedelta(minutes=5), session)
    app.update(NOW + timedelta(minutes=10), session)
    assert len(session.calls) == 2
    app.update(NOW + timedelta(hours=1, minutes=5), session)
    assert len(session.calls) == 3


@pytest.mark.parametrize(
    "failure",
    [
        FakeResponse("", status_code=404),
        FakeResponse("<html>Not Found</html>"),  # a 200 with no grid in it
        OSError("connection reset"),
        ValueError("bad response"),
    ],
    ids=["non-200", "no-cells", "oserror", "valueerror"],
)
def test_a_failed_fetch_keeps_the_previous_grid(failure):
    app = _fetched()
    before = app.render(NOW)
    app.update(NOW + timedelta(hours=1), FakeSession(failure))
    assert app.render(NOW) == before


def test_a_failed_first_fetch_leaves_the_marquee():
    app = GithubGridApp("octocat")
    app.update(NOW, FakeSession(FakeResponse("<html>Not Found</html>")))
    assert app.render(NOW) == NO_DATA_FRAME


def test_a_failed_fetch_still_closes_the_response():
    response = FakeResponse("", status_code=503)
    GithubGridApp("octocat").update(NOW, FakeSession(response))
    assert response.closed


def test_a_fetch_that_fails_part_way_through_the_page_keeps_the_previous_grid():
    class Dropping(FakeResponse):
        def iter_content(self, chunk_size=1):
            yield self._body[:500]
            raise OSError("connection lost")

    app = _fetched()
    before = app.render(NOW)
    app.update(NOW + timedelta(hours=1), FakeSession(Dropping(_page())))
    assert app.render(NOW) == before


def test_the_new_grid_replaces_the_old_after_a_successful_refresh():
    app = _fetched()
    flat = _page(lambda row, col: 4)
    app.update(NOW + timedelta(hours=1), FakeSession(FakeResponse(flat)))
    frame = app.render(NOW)
    assert frame.rows[0].rows == _expected_rows(32, 2, lambda row, col: 4)


def test_strip_mode_shows_the_newest_32_weeks_at_two_pixels_a_day_with_the_icon():
    frame = _fetched("strip").render(NOW)
    assert frame == AppFrame(
        icon=GITHUB_ICON,
        rows=[Grid(x=0, y=17, rows=_expected_rows(32, 2), colors=SHADES)],
    )
    (grid,) = frame.rows
    assert len(grid.rows) == 14
    assert {len(row) for row in grid.rows} == {64}
    assert frame.fullscreen is False


def test_full_mode_shows_the_newest_16_weeks_at_four_pixels_a_day_full_screen_with_no_icon():
    frame = _fetched("full").render(NOW)
    assert frame == AppFrame(
        icon=None,
        rows=[Grid(x=0, y=2, rows=_expected_rows(16, 4), colors=SHADES)],
        fullscreen=True,
    )
    (grid,) = frame.rows
    assert len(grid.rows) == 28
    assert {len(row) for row in grid.rows} == {64}


def test_a_day_with_no_cell_is_not_drawn():
    # The newest column ends mid-week: its later days have no cell and stay layer 0.
    page = _page().replace('id="contribution-day-component-6-52" data-level="3"', 'id="x" data-level="3"')
    app = GithubGridApp("octocat")
    app.update(NOW, FakeSession(FakeResponse(page)))
    (grid,) = app.render(NOW).rows
    assert grid.rows[-1].endswith("00")
    assert grid.rows[-2].endswith("00")


def test_the_shades_are_indexed_by_layer_with_layer_zero_undrawn():
    assert SHADES == [None, "#000401", "#001005", "#002c0d", "#006e1e", "#00ff4a"]


def test_an_unchanged_grid_is_the_same_command_every_frame():
    app = _fetched()
    assert app.render(NOW) == app.render(NOW + timedelta(seconds=1))
    assert app.render(NOW).rows[0].rows is app.render(NOW).rows[0].rows


def test_each_shade_is_clearly_brighter_than_the_one_before():
    greens = [int(shade[3:5], 16) for shade in SHADES[1:]]
    assert greens[0] <= 16  # no contributions is barely lit
    assert greens[-1] == 255  # the most is full brightness
    assert all(later >= earlier * 1.5 for earlier, later in pairwise(greens))
