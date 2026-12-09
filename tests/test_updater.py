from datetime import datetime, timezone

import pytest

from matrix_apps.core.updater import (
    UPDATE_INTERVAL_SECONDS,
    UpdateError,
    Updater,
    changed_files,
    in_update_window,
    is_newer,
    meets_requirement,
    parse_version,
    validate_manifest,
)

SHA_A = "a" * 64
SHA_B = "b" * 64


def _manifest(version="v0.2.0", requirement=">=10.3", extra=()):
    files = [
        {"path": "boot.py", "sha256": SHA_A, "size": 10},
        {"path": "code.py", "sha256": SHA_A, "size": 10},
        {"path": "matrix_apps/core/scroll.py", "sha256": SHA_B, "size": 20},
        *extra,
    ]
    return {"version": version, "circuitpython": requirement, "files": files}


# --- versions


def test_a_release_tag_is_read_as_three_numbers():
    assert parse_version("v0.2.10") == (0, 2, 10)


@pytest.mark.parametrize("text", ["0.2.0", "v0.2", "v1.2.3-rc1", "", "vx.y.z", None, 5])
def test_text_that_is_not_a_release_tag_is_refused(text):
    with pytest.raises(ValueError, match="version"):
        parse_version(text)


def test_versions_compare_by_number_not_by_text():
    assert is_newer("v0.10.0", "v0.9.0") is True
    assert is_newer("v0.2.0", "v0.2.0") is False
    assert is_newer("v0.1.9", "v0.2.0") is False


def test_a_board_with_no_known_version_takes_any_release():
    assert is_newer("v0.0.1", None) is True


@pytest.mark.parametrize(
    ("requirement", "running", "expected"),
    [
        (">=10.3", (10, 3, 1), True),
        (">=10.3", (10, 4, 0), True),
        (">=10.3", (11, 0, 0), True),
        (">=10.3", (10, 2, 9), False),
        (">=10.3", (9, 9, 9), False),
        (">=10.3.2", (10, 3, 1), False),
    ],
)
def test_a_release_runs_on_a_circuitpython_at_least_as_new_as_it_asks(requirement, running, expected):
    assert meets_requirement(requirement, running) is expected


@pytest.mark.parametrize("requirement", ["10.3", "<=10.3", ">=ten", "", None, ">=10"])
def test_a_requirement_that_is_not_understood_is_refused(requirement):
    with pytest.raises(ValueError, match="circuitpython"):
        meets_requirement(requirement, (10, 3, 1))


# --- manifests


def test_a_good_manifest_is_returned_unchanged():
    manifest = _manifest()
    assert validate_manifest(manifest) is manifest


@pytest.mark.parametrize(
    "mutate",
    [
        lambda m: m.pop("version"),
        lambda m: m.pop("files"),
        lambda m: m.update(version="0.2.0"),
        lambda m: m.update(circuitpython="soon"),
        lambda m: m.update(files=[]),
        lambda m: m.update(files="boot.py"),
        lambda m: m["files"].append("code.py"),
        lambda m: m["files"].append({"path": "x.py", "sha256": SHA_A}),
        lambda m: m["files"].append({"path": "matrix_apps/x.py", "sha256": "xyz", "size": 1}),
        lambda m: m["files"].append({"path": "matrix_apps/x.py", "sha256": SHA_A.upper(), "size": 1}),
        lambda m: m["files"].append({"path": "matrix_apps/x.py", "sha256": SHA_A, "size": -1}),
        lambda m: m["files"].append({"path": "matrix_apps/x.py", "sha256": SHA_A, "size": True}),
        lambda m: m["files"].append({"path": "matrix_apps/x.py", "sha256": SHA_A, "size": 10**9}),
        lambda m: m["files"].append({"path": "matrix_apps/core/scroll.py", "sha256": SHA_A, "size": 1}),
        lambda m: m["files"].pop(0),  # boot.py missing
        lambda m: m["files"].pop(1),  # code.py missing
    ],
)
def test_a_manifest_that_is_malformed_is_refused(mutate):
    manifest = _manifest()
    mutate(manifest)
    with pytest.raises(ValueError):
        validate_manifest(manifest)


def test_a_manifest_that_is_not_an_object_is_refused():
    with pytest.raises(ValueError, match="manifest"):
        validate_manifest([])


@pytest.mark.parametrize(
    "path",
    [
        "config.json",
        "settings.toml",
        "lib/adafruit_requests.mpy",
        "fonts/3x5.bdf",
        "/matrix_apps/x.py",
        "matrix_apps/../config.json",
        "matrix_apps/../../etc/passwd",
        "matrix_apps//x.py",
        "matrix_apps\\x.py",
        "matrix_apps/",
        "matrix_apps/.hidden",
        "update/pending",
        "../code.py",
    ],
)
def test_a_manifest_may_only_name_the_board_code(path):
    manifest = _manifest(extra=[{"path": path, "sha256": SHA_A, "size": 1}])
    with pytest.raises(ValueError, match="path"):
        validate_manifest(manifest)


# --- which files to fetch


def test_only_files_whose_hash_differs_or_that_are_missing_are_fetched():
    local = {"boot.py": SHA_A, "code.py": SHA_B, "matrix_apps/core/scroll.py": None}
    wanted = [entry["path"] for entry in changed_files(_manifest(), local.get)]
    assert wanted == ["code.py", "matrix_apps/core/scroll.py"]


def test_nothing_is_fetched_when_every_file_matches():
    local = {"boot.py": SHA_A, "code.py": SHA_A, "matrix_apps/core/scroll.py": SHA_B}
    assert changed_files(_manifest(), local.get) == []


# --- the update window


def _utc(hour, minute=0):
    return datetime(2026, 12, 7, hour, minute, tzinfo=timezone.utc)  # adafruit_datetime has no datetime.UTC


def test_with_no_night_window_any_time_is_in_the_window():
    assert in_update_window(_utc(14), None) is True


def test_with_a_night_window_only_the_night_is_in_the_window():
    night = (22 * 60, 6 * 60, 0.2)
    assert in_update_window(_utc(2), night) is True
    assert in_update_window(_utc(14), night) is False


# --- the updater


class FakeIO:
    def __init__(self, current="v0.1.0", latest="v0.2.0", manifest=None, writable=True, rejected=None):
        self.current = current
        self.latest = latest
        self.manifest = manifest or _manifest(latest)
        self.writable = writable
        self.rejected = rejected
        self.pending = None
        self.local = {}
        self.calls = []
        self.fail_on = None
        self.announce_error = None
        self.blank_error = None
        self.restore_error = None

    def can_write(self):
        return self.writable

    def current_version(self):
        return self.current

    def rejected_version(self):
        return self.rejected

    def pending_version(self):
        return self.pending

    def latest_tag(self):
        self.calls.append("latest")
        if self.fail_on == "latest":
            raise UpdateError("network down")
        return self.latest

    def announce(self):
        self.calls.append("announce")
        if self.announce_error:
            raise self.announce_error

    def blank(self):
        self.calls.append("blank")
        if self.blank_error:
            raise self.blank_error

    def restore(self):
        self.calls.append("restore")
        if self.restore_error:
            raise self.restore_error

    def fetch_manifest(self, tag):
        self.calls.append(f"manifest {tag}")
        return self.manifest

    def local_sha256(self, path):
        return self.local.get(path)

    def download(self, tag, entry):
        self.calls.append(f"download {entry['path']}")
        if self.fail_on == entry["path"]:
            raise UpdateError("hash does not match")

    def install(self, tag, manifest, entries):
        self.calls.append(f"install {tag} {len(entries)}")

    def discard_staging(self):
        self.calls.append("discard")

    def restart(self):
        self.calls.append("restart")


class FakeClock:
    def __init__(self):
        self.seconds = 1000.0

    def __call__(self):
        return int(self.seconds * 1e9)

    def advance(self, seconds):
        self.seconds += seconds


@pytest.fixture
def clock():
    return FakeClock()


def _updater(io, clock, **kwargs):
    kwargs.setdefault("running", (10, 3, 1))
    return Updater(io, clock=clock, **kwargs)


def test_inside_the_window_a_newer_release_is_fetched_installed_and_the_board_restarted(clock):
    io = FakeIO()
    updater = _updater(io, clock)
    updater.step(_utc(3))
    assert io.calls[:3] == ["latest", "manifest v0.2.0", "announce"]
    assert io.calls[-2:] == ["install v0.2.0 3", "restart"]
    assert updater.status()["latest"] == "v0.2.0"


def test_only_the_files_that_changed_are_downloaded(clock):
    io = FakeIO()
    io.local = {"boot.py": SHA_A, "code.py": SHA_A}
    _updater(io, clock).step(_utc(3))
    assert [c for c in io.calls if c.startswith("download")] == ["download matrix_apps/core/scroll.py"]
    assert "install v0.2.0 1" in io.calls


def test_a_release_with_no_changed_files_still_records_the_new_version(clock):
    io = FakeIO()
    io.local = {"boot.py": SHA_A, "code.py": SHA_A, "matrix_apps/core/scroll.py": SHA_B}
    _updater(io, clock).step(_utc(3))
    assert io.calls[-2:] == ["install v0.2.0 0", "restart"]


def test_a_board_that_does_not_know_its_version_is_never_updated_automatically(clock):
    io = FakeIO(current=None)
    _updater(io, clock).step(_utc(3))
    assert io.calls == []


def test_a_board_that_does_not_know_its_version_can_be_updated_on_request(clock):
    io = FakeIO(current=None)
    updater = _updater(io, clock)
    updater.request("apply")
    updater.step(_utc(3))
    assert io.calls[-1] == "restart"


def test_outside_the_night_window_nothing_happens(clock):
    io = FakeIO()
    updater = _updater(io, clock, night=(22 * 60, 6 * 60, 0.2))
    updater.step(_utc(14))
    assert io.calls == []


def test_a_release_that_is_not_newer_is_left_alone(clock):
    io = FakeIO(current="v0.2.0")
    updater = _updater(io, clock)
    updater.step(_utc(3))
    assert io.calls == ["latest"]
    assert "up to date" in updater.status()["result"]


def test_a_release_that_was_rejected_is_not_tried_again(clock):
    io = FakeIO(rejected="v0.2.0")
    updater = _updater(io, clock)
    updater.step(_utc(3))
    assert io.calls == ["latest"]
    assert "rejected" in updater.status()["result"]


def test_a_newer_release_than_the_rejected_one_is_tried(clock):
    io = FakeIO(latest="v0.3.0", rejected="v0.2.0")
    _updater(io, clock).step(_utc(3))
    assert io.calls[-1] == "restart"


def test_the_check_repeats_only_after_the_interval(clock):
    io = FakeIO(current="v0.2.0")
    updater = _updater(io, clock)
    updater.step(_utc(3))
    clock.advance(UPDATE_INTERVAL_SECONDS - 1)
    updater.step(_utc(3))
    assert io.calls == ["latest"]
    clock.advance(2)
    updater.step(_utc(3))
    assert io.calls == ["latest", "latest"]


def test_a_failed_check_is_recorded_and_retried_after_the_interval_not_at_once(clock):
    io = FakeIO()
    io.fail_on = "latest"
    updater = _updater(io, clock)
    updater.step(_utc(3))
    updater.step(_utc(3))
    assert io.calls == ["latest"]
    assert "network down" in updater.status()["result"]


def test_a_download_that_fails_discards_what_was_staged_and_installs_nothing(clock):
    io = FakeIO()
    io.fail_on = "matrix_apps/core/scroll.py"
    updater = _updater(io, clock)
    updater.step(_utc(3))
    assert "discard" in io.calls
    assert not [c for c in io.calls if c.startswith("install") or c == "restart"]
    assert "hash does not match" in updater.status()["result"]


def test_a_manifest_for_another_version_is_refused(clock):
    io = FakeIO(manifest=_manifest("v0.9.0"))
    updater = _updater(io, clock)
    updater.step(_utc(3))
    assert not [c for c in io.calls if c.startswith("download") or c == "restart"]
    assert "v0.9.0" in updater.status()["result"]


def test_a_release_that_needs_a_newer_circuitpython_is_refused_and_says_why(clock):
    io = FakeIO(manifest=_manifest(requirement=">=11.0"))
    updater = _updater(io, clock)
    updater.step(_utc(3))
    assert not [c for c in io.calls if c.startswith("download") or c == "restart"]
    assert "CircuitPython" in updater.status()["result"]


def test_a_malformed_manifest_is_refused(clock):
    io = FakeIO(manifest={"version": "v0.2.0"})
    updater = _updater(io, clock)
    updater.step(_utc(3))
    assert "restart" not in io.calls
    assert "manifest" in updater.status()["result"]


def test_nothing_happens_when_updating_is_switched_off(clock):
    io = FakeIO()
    updater = _updater(io, clock, enabled=False)
    updater.step(_utc(3))
    assert io.calls == []
    assert updater.status()["state"] == "disabled"


def test_nothing_happens_while_the_flash_belongs_to_the_computer(clock):
    io = FakeIO(writable=False)
    updater = _updater(io, clock)
    updater.step(_utc(3))
    assert io.calls == []
    assert updater.status()["state"] == "usb"


def test_a_requested_check_looks_but_installs_nothing_whatever_the_time(clock):
    io = FakeIO()
    updater = _updater(io, clock, night=(22 * 60, 6 * 60, 0.2))
    assert updater.request("check") is True
    updater.step(_utc(14))
    assert io.calls == ["latest"]
    assert "v0.2.0 available" in updater.status()["result"]


def test_a_requested_apply_installs_whatever_the_time(clock):
    io = FakeIO()
    updater = _updater(io, clock, night=(22 * 60, 6 * 60, 0.2))
    assert updater.request("apply") is True
    updater.step(_utc(14))
    assert io.calls[-1] == "restart"


def test_a_request_is_served_once(clock):
    io = FakeIO(current="v0.2.0")
    updater = _updater(io, clock, night=(22 * 60, 6 * 60, 0.2))
    updater.request("check")
    updater.step(_utc(14))
    updater.step(_utc(14))
    assert io.calls == ["latest"]


def test_a_request_is_refused_when_updating_is_off_or_the_flash_is_the_computers(clock):
    assert _updater(FakeIO(), clock, enabled=False).request("check") is False
    assert _updater(FakeIO(writable=False), clock).request("apply") is False


def test_an_unknown_request_is_refused(clock):
    assert _updater(FakeIO(), clock).request("reboot") is False


def test_the_status_reports_the_running_version_and_when_nothing_has_happened(clock):
    io = FakeIO()
    status = _updater(io, clock).status()
    assert status["version"] == "v0.1.0"
    assert status["latest"] is None
    assert status["state"] == "idle"


def test_nothing_happens_while_an_earlier_release_waits_to_confirm_itself(clock):
    io = FakeIO()
    io.pending = "v0.1.5"
    updater = _updater(io, clock)
    updater.step(_utc(3))
    assert io.calls == []
    assert updater.status()["state"] == "pending"
    assert updater.request("apply") is False


def test_a_memory_error_while_updating_is_a_recorded_failure_not_a_crash(clock):
    io = FakeIO()
    io.download = lambda tag, entry: (_ for _ in ()).throw(MemoryError())
    updater = _updater(io, clock)
    updater.step(_utc(3))
    assert "failed" in updater.status()["result"]
    assert "discard" in io.calls


def test_paths_that_differ_only_in_case_are_the_same_file_on_the_board():
    manifest = _manifest(extra=[{"path": "matrix_apps/Core/scroll.py", "sha256": SHA_A, "size": 1}])
    with pytest.raises(ValueError, match="twice"):
        validate_manifest(manifest)


def test_the_status_says_whether_the_last_attempt_went_well(clock):
    io = FakeIO(current="v0.2.0")
    updater = _updater(io, clock)
    assert updater.status()["ok"] is None
    updater.step(_utc(3))
    assert updater.status()["ok"] is True  # up to date
    io.fail_on = "latest"
    updater.request("check")
    updater.step(_utc(3))
    assert updater.status()["ok"] is False


def test_a_release_that_was_rejected_is_not_a_good_outcome(clock):
    io = FakeIO(rejected="v0.2.0")
    updater = _updater(io, clock)
    updater.request("apply")
    updater.step(_utc(3))
    assert updater.status()["ok"] is False


def test_an_apply_that_is_waiting_is_not_turned_into_a_check_by_a_later_request(clock):
    io = FakeIO()
    updater = _updater(io, clock)
    updater.request("apply")
    updater.request("check")
    updater.step(_utc(3))
    assert io.calls[-1] == "restart"


def test_an_install_is_announced_once_after_the_manifest_is_accepted_and_before_any_download(clock):
    io = FakeIO()
    _updater(io, clock).step(_utc(3))
    assert io.calls[:3] == ["latest", "manifest v0.2.0", "announce"]
    assert io.calls.count("announce") == 1


@pytest.mark.parametrize(
    "io",
    [
        FakeIO(current="v0.2.0", latest="v0.2.0"),  # up to date
        FakeIO(current="v0.3.0", latest="v0.2.0"),  # the board is newer
        FakeIO(rejected="v0.2.0"),  # the release was rejected
    ],
)
def test_nothing_is_announced_when_nothing_will_be_installed(clock, io):
    _updater(io, clock).step(_utc(3))
    assert "announce" not in io.calls


def test_a_requested_check_does_not_announce(clock):
    io = FakeIO()
    updater = _updater(io, clock)
    updater.request("check")
    updater.step(_utc(3))
    assert io.calls == ["latest"]


def test_nothing_is_announced_when_an_update_is_blocked(clock):
    io = FakeIO(writable=False)
    _updater(io, clock).step(_utc(3))
    assert io.calls == []


def test_a_message_that_cannot_be_shown_does_not_stop_the_install(clock):
    io = FakeIO()
    io.announce_error = RuntimeError("display busy")
    updater = _updater(io, clock)
    updater.step(_utc(3))
    assert io.calls[-1] == "restart"
    assert updater.status()["ok"] is True


def test_a_release_whose_manifest_is_refused_is_not_announced(clock):
    io = FakeIO(manifest=_manifest("v0.9.9"))  # a manifest for another tag than the latest release
    updater = _updater(io, clock)
    updater.step(_utc(3))
    assert "announce" not in io.calls
    assert updater.status()["ok"] is False


def test_a_release_that_needs_a_newer_circuitpython_is_not_announced(clock):
    io = FakeIO(manifest=_manifest(requirement=">=99.0"))
    _updater(io, clock).step(_utc(3))
    assert "announce" not in io.calls


@pytest.mark.parametrize("error", [KeyError("size"), TypeError("x"), AttributeError("x"), IndexError("x")])
def test_any_failure_to_show_the_message_leaves_the_install_to_go_on(clock, error):
    io = FakeIO()
    io.announce_error = error
    _updater(io, clock).step(_utc(3))
    assert io.calls[-1] == "restart"


def test_the_panel_is_blanked_after_the_announcement_and_before_the_first_write(clock):
    io = FakeIO()
    _updater(io, clock).step(_utc(3))
    assert io.calls[:4] == ["latest", "manifest v0.2.0", "announce", "blank"]
    assert io.calls.index("blank") < min(i for i, call in enumerate(io.calls) if call.startswith("download"))
    assert io.calls.count("blank") == 1
    assert "restore" not in io.calls  # the restart that ends a good install lights the panel


@pytest.mark.parametrize(
    "io",
    [
        FakeIO(current="v0.2.0", latest="v0.2.0"),  # up to date
        FakeIO(current="v0.3.0", latest="v0.2.0"),  # the board is newer
        FakeIO(rejected="v0.2.0"),  # the release was rejected
        FakeIO(writable=False),  # the flash belongs to a computer
    ],
)
def test_the_panel_is_left_alone_when_nothing_will_be_installed(clock, io):
    _updater(io, clock).step(_utc(3))
    assert "blank" not in io.calls and "restore" not in io.calls


def test_a_requested_check_does_not_blank_the_panel(clock):
    io = FakeIO()
    updater = _updater(io, clock)
    updater.request("check")
    updater.step(_utc(3))
    assert "blank" not in io.calls


def test_a_release_whose_manifest_is_refused_does_not_blank_the_panel(clock):
    io = FakeIO(manifest=_manifest("v0.9.9"))
    _updater(io, clock).step(_utc(3))
    assert "blank" not in io.calls and "restart" not in io.calls


def test_the_panel_is_shown_again_when_the_install_fails(clock):
    io = FakeIO()
    io.fail_on = "code.py"
    updater = _updater(io, clock)
    updater.step(_utc(3))
    assert io.calls[-2:] == ["discard", "restore"]
    assert "restart" not in io.calls
    assert updater.status()["ok"] is False


@pytest.mark.parametrize("error", [OSError("x"), RuntimeError("x"), KeyError("x"), TypeError("x"), AttributeError("x")])
def test_a_panel_that_cannot_be_blanked_or_restored_does_not_stop_the_install(clock, error):
    io = FakeIO()
    io.blank_error = error
    _updater(io, clock).step(_utc(3))
    assert io.calls[-1] == "restart"

    io = FakeIO()
    io.fail_on = "code.py"
    io.restore_error = error
    updater = _updater(io, clock)
    updater.step(_utc(3))
    assert io.calls[-1] == "restore"
    assert updater.status()["ok"] is False
