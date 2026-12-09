import time

from .log import log
from .schedule import is_night

# The repository a board takes releases from unless update.repo says otherwise.
DEFAULT_REPO = "a1ecbr0wn/matrix"
# How long after an attempt the next automatic one may start.
UPDATE_INTERVAL_SECONDS = 24 * 60 * 60
# No file of the board code comes near this size; a manifest asking for more is refused as damaged.
MAX_FILE_BYTES = 300_000
ENTRY_POINTS = ("boot.py", "code.py")
PACKAGE_PREFIX = "matrix_apps/"
_HEX = "0123456789abcdef"


class UpdateError(Exception):
    """A step of an update failed in a way that leaves the board as it was: no network, a bad hash, a refusal."""


def parse_version(text):
    """The (major, minor, patch) numbers of a release tag such as "v0.2.10". Raises ValueError naming the version."""
    if not isinstance(text, str) or not text.startswith("v"):
        raise ValueError(f"version {text!r} is not a release tag such as v0.2.0")
    parts = text[1:].split(".")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        raise ValueError(f"version {text!r} is not a release tag such as v0.2.0")
    return int(parts[0]), int(parts[1]), int(parts[2])


def is_newer(candidate, current):
    """Whether release tag candidate is newer than release tag current; a current of None (unknown) is older."""
    if current is None:
        parse_version(candidate)
        return True
    return parse_version(candidate) > parse_version(current)


def meets_requirement(requirement, running):
    """Whether the CircuitPython (major, minor, patch) running meets a manifest's ">=MAJOR.MINOR[.PATCH]".

    Raises ValueError naming circuitpython for a requirement of any other form.
    """
    if not isinstance(requirement, str) or not requirement.startswith(">="):
        raise ValueError(f"circuitpython requirement {requirement!r} is not of the form >=10.3")
    parts = requirement[2:].split(".")
    if len(parts) not in (2, 3) or not all(part.isdigit() for part in parts):
        raise ValueError(f"circuitpython requirement {requirement!r} is not of the form >=10.3")
    needed = tuple(int(part) for part in parts)
    return tuple(running[: len(needed)]) >= needed


def _valid_path(path):
    """True for the entry points and for files under matrix_apps/ with no empty, hidden or backslashed parts."""
    if not isinstance(path, str) or not path:
        return False
    if path in ENTRY_POINTS:
        return True
    if not path.startswith(PACKAGE_PREFIX):
        return False
    return all(part and not part.startswith(".") and "\\" not in part for part in path.split("/"))


def _valid_entry(entry):
    """Raise ValueError unless entry is {"path", "sha256", "size"} for a board file, and return its path."""
    if not isinstance(entry, dict):
        raise ValueError(f"manifest file entry {entry!r} is not an object")  # noqa: TRY004 - callers catch ValueError
    path = entry.get("path")
    if not _valid_path(path):
        raise ValueError(f"manifest path {path!r} is not board code")
    digest = entry.get("sha256")
    if not isinstance(digest, str) or len(digest) != 64 or any(char not in _HEX for char in digest):
        raise ValueError(f"manifest sha256 for {path} is not 64 lowercase hex digits")
    size = entry.get("size")
    if not isinstance(size, int) or isinstance(size, bool) or not 0 <= size <= MAX_FILE_BYTES:
        raise ValueError(f"manifest size for {path} is not a number from 0 to {MAX_FILE_BYTES}")
    return path


def validate_manifest(manifest):
    """Return manifest if it is a well-formed release manifest, else raise ValueError saying what is wrong.

    It has a version tag, a circuitpython requirement, and a list of files, each with a path, a lowercase hex
    SHA-256 and a size. A path is boot.py, code.py, or a file under matrix_apps/; nothing else, so a release can
    never write to config.json, settings.toml, lib/ or the update directory. Both entry points must be listed, and
    no path twice.
    """
    if not isinstance(manifest, dict):
        raise ValueError("manifest is not an object")  # noqa: TRY004 - callers catch ValueError
    for key in ("version", "circuitpython", "files"):
        if key not in manifest:
            raise ValueError(f"manifest has no {key}")
    parse_version(manifest["version"])
    meets_requirement(manifest["circuitpython"], (0, 0, 0))
    files = manifest["files"]
    if not isinstance(files, list) or not files:
        raise ValueError("manifest has no files")
    paths = [_valid_entry(entry) for entry in files]
    # The board's flash is not case sensitive, so two paths that differ only in case are one file.
    if len({path.lower() for path in paths}) != len(paths):
        raise ValueError("manifest lists a file twice")
    for entry in ENTRY_POINTS:
        if entry not in paths:
            raise ValueError(f"manifest does not list {entry}")
    return manifest


def changed_files(manifest, local_sha256):
    """The manifest's file entries that differ from the board: those where local_sha256(path), the hex SHA-256 of
    the file on the board or None if it is not there, is not the manifest's."""
    return [entry for entry in manifest["files"] if local_sha256(entry["path"]) != entry["sha256"]]


def in_update_window(now, night, tz_name=None):
    """Whether an automatic update may install at now: always when there is no night window, else only inside it.

    night is the (start, end, brightness) tuple from check_night, and tz_name the display's time zone.
    """
    return night is None or is_night(now, night, tz_name)


class Updater:
    """Checks for a new release and installs it, one step() at a time from the main loop.

    The board's side of the work (network, files, restart) is done by `io`, which provides can_write(),
    current_version(), rejected_version(), pending_version(), latest_tag(), announce(), blank(), restore(),
    fetch_manifest(tag), local_sha256(path), download(tag, entry), install(tag, manifest, entries), discard_staging()
    and restart();
    the io raises UpdateError, OSError or ValueError for a failure. Nothing here touches the board, so the rules are
    tested on a computer.

    Automatically, an update is looked for once an interval, only when the board knows its version, and only inside
    the night window (see in_update_window). A newer release found this way is fetched, verified and installed, and
    the board restarts. request("check") looks for a release at the next step, and request("apply") installs one
    whatever the time; both are subject to the same blocks. Nothing happens when updating is off, when the flash
    belongs to a computer over USB, or while an installed release is unconfirmed (state "pending", see status()).
    """

    def __init__(
        self,
        io,
        enabled=True,
        night=None,
        tz_name=None,
        running=(0, 0, 0),
        interval=UPDATE_INTERVAL_SECONDS,
        clock=time.monotonic_ns,
    ):
        """io is as for the class; running is the CircuitPython (major, minor, patch) the board runs; clock returns
        integer nanoseconds, as for ScrollState."""
        self.io = io
        self.enabled = enabled
        self.night = night
        self.tz_name = tz_name
        self.running = running
        self.interval = interval
        self._clock = clock
        self._last_attempt = None
        self._requested = None
        self._latest = None
        self._result = None
        self._checked = None
        self._ok = None

    def _blocked(self):
        """Why nothing can be installed now: "disabled" when updating is off, "usb" when the flash is the computer's,
        "pending" while an installed release has not yet confirmed itself (a second install would destroy its
        rollback target), else None."""
        if not self.enabled:
            return "disabled"
        if not self.io.can_write():
            return "usb"
        if self.io.pending_version() is not None:
            return "pending"
        return None

    def request(self, action):
        """Ask for "check" or "apply" at the next step. Returns False, and asks for nothing, for any other action,
        or when updating is off, the flash is the computer's, or an earlier release is waiting to confirm itself.
        A "check" does not replace an "apply" that is already waiting."""
        if action not in ("check", "apply") or self._blocked() is not None:
            return False
        if self._requested != "apply":  # an apply that is waiting is not turned into a check
            self._requested = action
        return True

    def status(self):
        """{"state", "version", "latest", "checked", "result", "ok"}: state is "disabled", "usb", "pending" or "idle";
        version is the release the board runs; latest the newest release seen or None; checked the time of the last
        attempt as ISO text or None; result what the last attempt came to, in words, or None; ok whether that was
        a success (False for a failure or a rejected release, None before any attempt)."""
        return {
            "state": self._blocked() or "idle",
            "version": self.io.current_version(),
            "latest": self._latest,
            "checked": self._checked,
            "result": self._result,
            "ok": self._ok,
        }

    def _due(self, now):
        """Whether an automatic attempt is due: the board knows its version (one that was loaded by hand, as when
        developing, is never overwritten), it is inside the window, and an interval has passed since the last."""
        if self.io.current_version() is None:
            return False
        if not in_update_window(now, self.night, self.tz_name):
            return False
        if self._last_attempt is None:
            return True
        return (self._clock() - self._last_attempt) / 1e9 >= self.interval

    def step(self, now):
        """Do what is due at now (a timezone-aware datetime): serve a request, or run an automatic attempt.

        An attempt that fails is recorded in status() and logged, and the next automatic one waits for the
        interval. After a successful install this does not return: the board restarts.
        """
        if self._blocked() is not None:
            self._requested = None
            return
        requested, self._requested = self._requested, None
        if requested is None:
            if not self._due(now):
                return
            apply = True
        else:
            apply = requested == "apply"
        self._last_attempt = self._clock()
        self._checked = now.isoformat()
        try:
            self._attempt(apply)
        except (UpdateError, OSError, ValueError, MemoryError, RuntimeError) as error:
            self._finish(f"failed: {error}", ok=False)

    def _finish(self, text, ok=True):
        """Record and log what an attempt came to; ok is False when the owner should treat it as a failure."""
        self._result = text
        self._ok = ok
        log(f"update: {text}")

    def _display(self, call, what):
        """Run an io call that only changes what the panel shows (`call`), logging "update: could not <what>: <error>"
        for a failure; the panel never stops an install, so nothing is raised."""
        try:
            call()
        except (
            OSError,
            ValueError,
            RuntimeError,
            MemoryError,
            KeyError,
            TypeError,
            AttributeError,
            IndexError,
        ) as error:
            log(f"update: could not {what}: {error}")

    def _announce(self):
        """Tell the io that an install is starting, so that it can show the owner; a failure to show it is logged and
        never stops the install. Called once the manifest is accepted, so a release that will not install is not
        announced."""
        self._display(self.io.announce, "show the update message")

    def _attempt(self, apply):
        """Look at the latest release and, when apply is true and it is newer, check its manifest, announce the install
        through the io, blank the panel while the files are written, then download the changed files, install them and
        restart. The panel is shown again if the install fails, since the board then carries on."""
        tag = self.io.latest_tag()
        parse_version(tag)
        self._latest = tag
        current = self.io.current_version()
        if tag == self.io.rejected_version():
            self._finish(f"{tag} was rejected after a failed start, so it is not tried again", ok=False)
            return
        if not is_newer(tag, current):
            self._finish(f"up to date at {current}")
            return
        if not apply:
            self._finish(f"{tag} available")
            return
        manifest = validate_manifest(self.io.fetch_manifest(tag))
        if manifest["version"] != tag:
            raise ValueError(f"manifest is for {manifest['version']}, not {tag}")
        if not meets_requirement(manifest["circuitpython"], self.running):
            running = ".".join(str(part) for part in self.running)
            raise ValueError(f"{tag} needs CircuitPython {manifest['circuitpython']}, this board runs {running}")
        self._announce()
        entries = changed_files(manifest, self.io.local_sha256)
        # Writing the flash disturbs the panel's scan, so the panel is blank from the first write until the restart.
        self._display(self.io.blank, "blank the panel")
        try:
            for entry in entries:
                self.io.download(tag, entry)
            self.io.install(tag, manifest, entries)
        except (UpdateError, OSError, ValueError, MemoryError, RuntimeError):
            self.io.discard_staging()
            self._display(self.io.restore, "show the panel again")
            raise
        self._finish(f"installed {tag}, restarting")
        self.io.restart()
