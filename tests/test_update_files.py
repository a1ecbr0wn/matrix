import hashlib
import os

import pytest

from matrix_apps.core import update_files as uf


def _put(root, path, text):
    target = os.path.join(root, path)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w") as f:
        f.write(text)


def _get(root, path):
    with open(os.path.join(root, path)) as f:
        return f.read()


def _exists(root, path):
    return os.path.exists(os.path.join(root, path))


def _entry(path, text):
    return {"path": path, "sha256": hashlib.sha256(text.encode()).hexdigest(), "size": len(text)}


@pytest.fixture
def root(tmp_path):
    _put(str(tmp_path), "boot.py", "old boot")
    _put(str(tmp_path), "code.py", "old code")
    _put(str(tmp_path), "matrix_apps/core/scroll.py", "old scroll")
    _put(str(tmp_path), "config.json", "OWNER CONFIG")
    _put(str(tmp_path), "VERSION", "v0.1.0\n")
    return str(tmp_path)


def _stage(root, tag, files):
    """Put the downloaded files where download() leaves them, and return their manifest entries."""
    entries = []
    for path, text in files.items():
        _put(root, f"update/staging/{path}", text)
        entries.append(_entry(path, text))
    return entries


def test_a_missing_file_reads_as_none_and_a_present_one_as_its_trimmed_text(root):
    assert uf.read_text(root, "nope") is None
    assert uf.read_text(root, "VERSION") == "v0.1.0"


def test_the_sha256_of_a_file_is_its_hex_digest_and_a_missing_file_has_none(root):
    assert uf.sha256_of_file(root, "code.py") == hashlib.sha256(b"old code").hexdigest()
    assert uf.sha256_of_file(root, "nope.py") is None


def test_a_large_file_is_hashed_in_chunks(root):
    data = "x" * (uf.CHUNK * 3 + 17)
    _put(root, "matrix_apps/big.py", data)
    assert uf.sha256_of_file(root, "matrix_apps/big.py") == hashlib.sha256(data.encode()).hexdigest()


def test_remove_tree_removes_files_and_directories_and_ignores_what_is_not_there(root):
    uf.remove_tree(root, "matrix_apps")
    uf.remove_tree(root, "matrix_apps")
    assert not _exists(root, "matrix_apps")


def test_install_replaces_the_changed_files_and_keeps_the_old_ones(root):
    entries = _stage(root, "v0.2.0", {"code.py": "new code", "matrix_apps/core/scroll.py": "new scroll"})
    uf.install(root, "v0.2.0", entries)
    assert _get(root, "code.py") == "new code"
    assert _get(root, "matrix_apps/core/scroll.py") == "new scroll"
    assert _get(root, "boot.py") == "old boot"
    assert _get(root, "previous/code.py") == "old code"
    assert _get(root, "previous/matrix_apps/core/scroll.py") == "old scroll"
    assert uf.read_text(root, "VERSION") == "v0.2.0"
    assert _get(root, "previous/VERSION") == "v0.1.0\n"
    assert uf.read_text(root, "update/pending") == "v0.2.0"
    assert uf.read_text(root, "update/boots") == "0"


def test_install_never_touches_the_owners_files(root):
    entries = _stage(root, "v0.2.0", {"code.py": "new code"})
    uf.install(root, "v0.2.0", entries)
    assert _get(root, "config.json") == "OWNER CONFIG"


def test_install_creates_the_directories_a_new_file_needs(root):
    entries = _stage(root, "v0.2.0", {"matrix_apps/apps/train_new.py": "new app"})
    uf.install(root, "v0.2.0", entries)
    assert _get(root, "matrix_apps/apps/train_new.py") == "new app"


def test_the_previous_files_of_an_earlier_install_are_cleared_first(root):
    uf.install(root, "v0.2.0", _stage(root, "v0.2.0", {"code.py": "second"}))
    uf.confirm(root)
    uf.install(root, "v0.3.0", _stage(root, "v0.3.0", {"boot.py": "third boot"}))
    assert not _exists(root, "previous/code.py")
    assert _get(root, "previous/boot.py") == "old boot"


def test_a_boot_with_nothing_pending_does_nothing(root):
    assert uf.begin_boot(root) == "none"


def test_the_first_boots_after_an_install_are_tried(root):
    uf.install(root, "v0.2.0", _stage(root, "v0.2.0", {"code.py": "new code"}))
    assert [uf.begin_boot(root) for _ in range(uf.MAX_BOOTS)] == ["trying"] * uf.MAX_BOOTS
    assert _get(root, "code.py") == "new code"


def test_a_release_that_never_confirms_is_rolled_back_on_the_boot_after_the_last_try(root):
    uf.install(root, "v0.2.0", _stage(root, "v0.2.0", {"code.py": "new code", "matrix_apps/apps/new.py": "x"}))
    for _ in range(uf.MAX_BOOTS):
        uf.begin_boot(root)
    assert uf.begin_boot(root) == "rolled_back"
    assert _get(root, "code.py") == "old code"
    assert _get(root, "matrix_apps/core/scroll.py") == "old scroll"
    assert not _exists(root, "matrix_apps/apps/new.py")
    assert uf.read_text(root, "VERSION") == "v0.1.0"
    assert uf.read_text(root, "update/rejected") == "v0.2.0"
    assert uf.read_text(root, "update/pending") is None
    assert uf.read_text(root, "update/boots") is None
    assert uf.begin_boot(root) == "none"


def test_rolling_back_never_touches_the_owners_files(root):
    uf.install(root, "v0.2.0", _stage(root, "v0.2.0", {"code.py": "new code"}))
    uf.roll_back(root)
    assert _get(root, "config.json") == "OWNER CONFIG"


def test_a_board_that_had_no_version_file_has_none_again_after_a_rollback(root):
    os.remove(os.path.join(root, "VERSION"))
    uf.install(root, "v0.2.0", _stage(root, "v0.2.0", {"code.py": "new code"}))
    uf.roll_back(root)
    assert not _exists(root, "VERSION")


def test_confirming_clears_the_pending_state_but_keeps_the_previous_files(root):
    uf.install(root, "v0.2.0", _stage(root, "v0.2.0", {"code.py": "new code"}))
    uf.begin_boot(root)
    uf.confirm(root)
    assert uf.begin_boot(root) == "none"
    assert uf.read_text(root, "update/boots") is None
    assert not _exists(root, "update/staging")
    assert _get(root, "previous/code.py") == "old code"
    assert uf.read_text(root, "update/rejected") is None


def test_a_rejected_release_survives_a_later_confirm(root):
    uf.install(root, "v0.2.0", _stage(root, "v0.2.0", {"code.py": "bad"}))
    uf.roll_back(root)
    uf.install(root, "v0.3.0", _stage(root, "v0.3.0", {"code.py": "good"}))
    uf.confirm(root)
    assert uf.read_text(root, "update/rejected") == "v0.2.0"


def test_an_install_that_fails_part_way_restores_what_it_had_moved(root):
    entries = _stage(root, "v0.2.0", {"boot.py": "new boot", "code.py": "new code"})
    os.remove(os.path.join(root, "update/staging/code.py"))  # the second file is not there to move
    with pytest.raises(OSError):
        uf.install(root, "v0.2.0", entries)
    assert _get(root, "boot.py") == "old boot"
    assert _get(root, "code.py") == "old code"
    assert uf.read_text(root, "VERSION") == "v0.1.0"
    assert uf.read_text(root, "update/pending") is None


def test_discarding_the_staging_area_removes_only_the_downloads(root):
    _stage(root, "v0.2.0", {"code.py": "new code"})
    uf.remove_tree(root, uf.STAGING)
    assert not _exists(root, "update/staging")
    assert _get(root, "code.py") == "old code"


def _snapshot(root):
    """Every file under root as {path: text}, so a whole tree can be compared before and after."""
    found = {}
    for directory, _, names in os.walk(root):
        for name in names:
            path = os.path.join(directory, name)
            with open(path) as f:
                found[os.path.relpath(path, root)] = f.read()
    return found


def _app_files(snapshot):
    """The part of a snapshot that is the board's code and the owner's files, without the update bookkeeping."""
    return {path: text for path, text in snapshot.items() if not path.startswith(("update", "previous"))}


def test_a_boot_after_a_power_cut_in_the_middle_of_an_install_puts_the_old_release_back(root, monkeypatch):
    before = _snapshot(root)
    real_rename = os.rename
    renames = 0

    class PowerCut(BaseException):
        pass

    def cut_on(number):
        def rename(source, target):
            nonlocal renames
            renames += 1
            if renames == number:
                raise PowerCut
            real_rename(source, target)

        return rename

    # Every move an install makes: for each of three files the old one to PREVIOUS and the staged one in, then VERSION.
    for number in range(1, 8):
        renames = 0
        for path in ("update", "previous"):
            uf.remove_tree(root, path)
        for path, text in {
            "boot.py": "old boot",
            "code.py": "old code",
            "matrix_apps/core/scroll.py": "old scroll",
        }.items():
            _put(root, path, text)
        _put(root, "VERSION", "v0.1.0\n")
        entries = _stage(
            root, "v0.2.0", {"boot.py": "new boot", "code.py": "new code", "matrix_apps/core/scroll.py": "n"}
        )
        monkeypatch.setattr(os, "rename", cut_on(number))
        with pytest.raises(PowerCut):
            uf.install(root, "v0.2.0", entries)
        monkeypatch.setattr(os, "rename", real_rename)
        assert uf.begin_boot(root) == "rolled_back"
        assert _app_files(_snapshot(root)) == _app_files(before)
        assert uf.read_text(root, "update/rejected") is None  # a power cut is not the release's fault


def test_a_release_cannot_be_confirmed_while_its_install_is_unfinished(root):
    uf.install(root, "v0.2.0", _stage(root, "v0.2.0", {"code.py": "new code"}))
    uf.write_text(root, uf.INSTALLING, "")
    assert uf.confirm(root) is False
    assert uf.read_text(root, uf.PENDING) == "v0.2.0"


def test_a_finished_install_can_be_confirmed(root):
    uf.install(root, "v0.2.0", _stage(root, "v0.2.0", {"code.py": "new code"}))
    assert not _exists(root, uf.INSTALLING)
    assert uf.confirm(root) is True


def test_a_release_gets_exactly_max_boots_and_is_rolled_back_on_the_next(root):
    uf.install(root, "v0.2.0", _stage(root, "v0.2.0", {"code.py": "new code"}))
    outcomes = [uf.begin_boot(root) for _ in range(uf.MAX_BOOTS + 1)]
    assert outcomes == ["trying"] * uf.MAX_BOOTS + ["rolled_back"]


def test_a_rollback_records_the_rejected_release_before_clearing_the_pending_mark(root, monkeypatch):
    uf.install(root, "v0.2.0", _stage(root, "v0.2.0", {"code.py": "new code"}))
    real_remove = os.remove

    def remove(path):
        if path.endswith("update/pending"):
            assert uf.read_text(root, "update/rejected") == "v0.2.0"
        real_remove(path)

    monkeypatch.setattr(os, "remove", remove)
    uf.roll_back(root)


def test_a_failure_while_writing_the_marks_leaves_the_old_release_in_place(root, monkeypatch):
    before = _snapshot(root)
    entries = _stage(root, "v0.2.0", {"code.py": "new code"})
    real_open = open

    def failing_open(path, *args, **kwargs):
        if str(path).endswith("update/pending"):
            raise OSError("no space")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr("builtins.open", failing_open)
    with pytest.raises(OSError):
        uf.install(root, "v0.2.0", entries)
    monkeypatch.undo()
    assert _app_files(_snapshot(root)) == _app_files(before)


def test_is_pending_is_true_for_a_pending_release_whatever_its_text(root):
    assert uf.is_pending(root) is False
    uf.write_text(root, uf.PENDING, "")
    assert uf.is_pending(root) is True
