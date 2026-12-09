import hashlib
import json
import os

import pytest

from matrix_apps.core import update_files as uf
from matrix_apps.core.updater import UpdateError
from matrix_apps.hardware.updater_io import API_URL, BoardUpdateIO

REPO = "someone/matrix"


class Response:
    def __init__(self, status=200, body=b"", chunk_sizes=None):
        self.status_code = status
        self._body = body
        self.closed = False

    def json(self):
        return json.loads(self._body)

    def iter_content(self, chunk_size=1):
        for start in range(0, len(self._body), chunk_size):
            yield self._body[start : start + chunk_size]

    def close(self):
        self.closed = True


class Session:
    def __init__(self, responses):
        self.responses = dict(responses)
        self.requests = []

    def get(self, url, **kwargs):
        self.requests.append((url, kwargs))
        response = self.responses[url]
        if isinstance(response, Exception):
            raise response
        return response


@pytest.fixture
def root(tmp_path):
    (tmp_path / "code.py").write_text("old code")
    (tmp_path / "VERSION").write_text("v0.1.0")
    return str(tmp_path)


def _io(root, session, writable=True, resets=None):
    return BoardUpdateIO(
        session,
        REPO,
        root=root,
        writable=lambda: writable,
        reset=(lambda: resets.append(1)) if resets is not None else (lambda: None),
    )


def test_the_latest_tag_is_read_from_the_github_api(root):
    session = Session(
        {API_URL.format(repo=REPO): Response(body=json.dumps({"tag_name": "v0.2.0", "assets": []}).encode())}
    )
    assert _io(root, session).latest_tag() == "v0.2.0"
    _url, kwargs = session.requests[0]
    assert "User-Agent" in kwargs["headers"]


def test_a_response_is_closed_after_it_is_read(root):
    response = Response(body=json.dumps({"tag_name": "v0.2.0"}).encode())
    _io(root, Session({API_URL.format(repo=REPO): response})).latest_tag()
    assert response.closed


@pytest.mark.parametrize("status", [403, 404, 500])
def test_a_bad_status_is_an_update_error_naming_it(root, status):
    session = Session({API_URL.format(repo=REPO): Response(status=status)})
    with pytest.raises(UpdateError, match=str(status)):
        _io(root, session).latest_tag()


@pytest.mark.parametrize("error", [OSError("no route"), RuntimeError("socket"), ValueError("bad json")])
def test_a_network_failure_is_an_update_error(root, error):
    session = Session({API_URL.format(repo=REPO): error})
    with pytest.raises(UpdateError):
        _io(root, session).latest_tag()


def test_a_reply_without_a_tag_is_an_update_error(root):
    session = Session({API_URL.format(repo=REPO): Response(body=b"{}")})
    with pytest.raises(UpdateError, match="tag"):
        _io(root, session).latest_tag()


def test_the_manifest_is_fetched_from_the_release_assets(root):
    url = f"https://github.com/{REPO}/releases/download/v0.2.0/manifest.json"
    session = Session({url: Response(body=json.dumps({"version": "v0.2.0"}).encode())})
    assert _io(root, session).fetch_manifest("v0.2.0") == {"version": "v0.2.0"}


def test_the_running_version_and_the_rejected_one_come_from_their_files(root):
    io = _io(root, Session({}))
    assert io.current_version() == "v0.1.0"
    assert io.rejected_version() is None
    uf.write_text(root, uf.REJECTED, "v0.3.0")
    assert io.rejected_version() == "v0.3.0"


def test_a_board_with_no_version_file_has_no_version(tmp_path):
    assert _io(str(tmp_path), Session({})).current_version() is None


def test_the_local_hash_is_that_of_the_file_on_the_board(root):
    assert _io(root, Session({})).local_sha256("code.py") == hashlib.sha256(b"old code").hexdigest()


def test_whether_the_board_can_write_is_asked_of_the_storage(root):
    assert _io(root, Session({}), writable=False).can_write() is False


def _entry(path, data):
    return {"path": path, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}


def _raw(tag, path):
    return f"https://raw.githubusercontent.com/{REPO}/{tag}/{path}"


def test_a_download_is_staged_in_chunks_after_its_hash_matches(root):
    data = b"new scroll\n" * 200
    session = Session({_raw("v0.2.0", "matrix_apps/core/scroll.py"): Response(body=data)})
    _io(root, session).download("v0.2.0", _entry("matrix_apps/core/scroll.py", data))
    with open(os.path.join(root, "update/staging/matrix_apps/core/scroll.py"), "rb") as f:
        assert f.read() == data


def test_a_download_with_the_wrong_hash_is_deleted_and_refused(root):
    session = Session({_raw("v0.2.0", "code.py"): Response(body=b"tampered")})
    entry = _entry("code.py", b"original")  # the same length as the tampered body
    with pytest.raises(UpdateError, match="hash"):
        _io(root, session).download("v0.2.0", entry)
    assert not os.path.exists(os.path.join(root, "update/staging/code.py"))


def test_a_download_of_the_wrong_size_is_refused_even_if_it_were_to_hash_right(root):
    data = b"abc"
    entry = _entry("code.py", data)
    entry["size"] = 99
    session = Session({_raw("v0.2.0", "code.py"): Response(body=data)})
    with pytest.raises(UpdateError, match="size"):
        _io(root, session).download("v0.2.0", entry)


def test_a_download_that_is_not_ok_is_refused(root):
    session = Session({_raw("v0.2.0", "code.py"): Response(status=404)})
    with pytest.raises(UpdateError, match="404"):
        _io(root, session).download("v0.2.0", _entry("code.py", b"x"))


def test_install_and_discard_and_restart_go_through_to_the_files_and_the_board(root):
    resets = []
    data = b"new code"
    session = Session({_raw("v0.2.0", "code.py"): Response(body=data)})
    io = _io(root, session, resets=resets)
    entry = _entry("code.py", data)
    io.download("v0.2.0", entry)
    io.install("v0.2.0", {"files": [entry]}, [entry])
    assert uf.read_text(root, "code.py") == "new code"
    io.discard_staging()
    io.restart()
    assert resets == [1]


def test_the_pending_release_is_read_from_its_mark(root):
    io = _io(root, Session({}))
    assert io.pending_version() is None
    uf.write_text(root, uf.PENDING, "v0.2.0")
    assert io.pending_version() == "v0.2.0"


def test_a_download_that_breaks_part_way_is_deleted_and_refused(root):
    class Broken(Response):
        def iter_content(self, chunk_size=1):
            yield b"half"
            raise OSError("connection lost")

    session = Session({_raw("v0.2.0", "code.py"): Broken(body=b"")})
    with pytest.raises(UpdateError, match="failed"):
        _io(root, session).download("v0.2.0", _entry("code.py", b"whole file"))
    assert not os.path.exists(os.path.join(root, "update/staging/code.py"))


def test_the_response_is_closed_after_a_download_whether_or_not_it_is_kept(root):
    good = Response(body=b"abc")
    bad = Response(body=b"abd")
    session = Session({_raw("v0.2.0", "a.py"): good, _raw("v0.2.0", "b.py"): bad})
    io = _io(root, session)
    io.download("v0.2.0", _entry("a.py", b"abc"))
    with pytest.raises(UpdateError):
        io.download("v0.2.0", _entry("b.py", b"abc"))
    assert good.closed and bad.closed


def test_announce_calls_what_the_board_gave_it(root):
    shown = []
    io = BoardUpdateIO(Session({}), REPO, root=root, announce=lambda: shown.append("updating"))
    io.announce()
    assert shown == ["updating"]


def test_blank_and_restore_call_what_the_board_gave_them(root):
    shown = []
    io = BoardUpdateIO(
        Session({}), REPO, root=root, blank=lambda: shown.append("blank"), restore=lambda: shown.append("restore")
    )
    io.blank()
    io.restore()
    assert shown == ["blank", "restore"]


def test_blank_and_restore_do_nothing_by_default(root):
    io = BoardUpdateIO(Session({}), REPO, root=root)
    io.blank()
    io.restore()


def test_announce_does_nothing_by_default(root):
    BoardUpdateIO(Session({}), REPO, root=root).announce()
