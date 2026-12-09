import binascii
import hashlib

from ..core import update_files
from ..core.updater import UpdateError

API_URL = "https://api.github.com/repos/{repo}/releases/latest"
MANIFEST_URL = "https://github.com/{repo}/releases/download/{tag}/manifest.json"
RAW_URL = "https://raw.githubusercontent.com/{repo}/{tag}/{path}"
# What adafruit_requests and the socket layer raise on a network problem, besides OSError.
_NETWORK_ERRORS = (OSError, RuntimeError, ValueError, MemoryError)
CHUNK = 512


class BoardUpdateIO:
    """The board's side of Updater: GitHub over the network, the release files on the flash, and the restart.

    session is an adafruit_requests session (or anything with get(url, headers=...)). repo is "owner/name".
    root is the filesystem root, "" on the board; writable is a function returning whether the board may write the
    flash (false while a computer has it over USB); reset restarts the board; announce is called once when an install
    is about to start, so that the board can show that it is updating; blank is called just before the files are
    written, so that the panel is dark while the flash is busy, and restore when the install fails, so that it is lit
    again. Every failure of the network, a
    status other than 200, or a download that does not match its manifest entry is raised as UpdateError.
    """

    def __init__(
        self,
        session,
        repo,
        root="",
        writable=lambda: True,
        reset=lambda: None,
        announce=lambda: None,
        blank=lambda: None,
        restore=lambda: None,
    ):
        self.session = session
        self.repo = repo
        self.root = root
        self._writable = writable
        self._reset = reset
        self._announce = announce
        self._blank = blank
        self._restore = restore

    def _get(self, url):
        """GET url and return the response, which the caller must close. UpdateError for a failure or a status
        other than 200."""
        try:
            response = self.session.get(url, headers={"User-Agent": "matrix-display"})
        except _NETWORK_ERRORS as error:
            raise UpdateError(f"could not reach {url.split('/')[2]}: {error}")
        if response.status_code != 200:
            status = response.status_code
            response.close()
            raise UpdateError(f"HTTP {status} from {url.split('/')[2]}")
        return response

    def _get_json(self, url):
        """The JSON object at url, or UpdateError."""
        response = self._get(url)
        try:
            return response.json()
        except _NETWORK_ERRORS as error:
            raise UpdateError(f"bad reply from {url.split('/')[2]}: {error}")
        finally:
            response.close()

    def announce(self):
        """Tell the board that an install is about to start."""
        self._announce()

    def blank(self):
        """Tell the board to turn its panel off while the install writes the flash."""
        self._blank()

    def restore(self):
        """Tell the board to turn its panel on again after an install that failed."""
        self._restore()

    def can_write(self):
        """Whether the board may write its flash."""
        return self._writable()

    def current_version(self):
        """The release tag in VERSION, or None when the board has never been updated."""
        return update_files.read_text(self.root, update_files.VERSION)

    def rejected_version(self):
        """The release tag a failed start sent back to the previous release, or None."""
        return update_files.read_text(self.root, update_files.REJECTED)

    def pending_version(self):
        """The release tag of an installed release that has not confirmed itself, or None. While it is set, the
        Updater installs nothing."""
        return update_files.read_text(self.root, update_files.PENDING)

    def latest_tag(self):
        """The tag of the repository's latest release. UpdateError if GitHub gives none."""
        release = self._get_json(API_URL.format(repo=self.repo))
        tag = release.get("tag_name") if isinstance(release, dict) else None
        if not isinstance(tag, str):
            raise UpdateError("the latest release has no tag")
        return tag

    def fetch_manifest(self, tag):
        """The manifest.json attached to release tag, as parsed JSON (checked by validate_manifest)."""
        return self._get_json(MANIFEST_URL.format(repo=self.repo, tag=tag))

    def local_sha256(self, path):
        """The hex SHA-256 of a board file, or None if it is not there."""
        return update_files.sha256_of_file(self.root, path)

    def download(self, tag, entry):
        """Fetch one manifest entry from the repository at tag into the staging area.

        The file is hashed as it arrives, and kept only if its size and SHA-256 are the entry's; otherwise it is
        deleted and UpdateError says which differed.
        """
        path = entry["path"]
        staged = f"{update_files.STAGING}/{path}"
        update_files.makedirs(self.root, staged.rsplit("/", 1)[0])
        response = self._get(RAW_URL.format(repo=self.repo, tag=tag, path=path))
        digest = hashlib.new("sha256")
        size = 0
        try:
            try:
                with open(f"{self.root}/{staged}", "wb") as f:
                    for chunk in response.iter_content(CHUNK):
                        f.write(chunk)
                        digest.update(chunk)
                        size += len(chunk)
            except _NETWORK_ERRORS as error:
                update_files.remove_file(self.root, staged)
                raise UpdateError(f"download of {path} failed: {error}")
        finally:
            response.close()
        if size != entry["size"]:
            update_files.remove_file(self.root, staged)
            raise UpdateError(f"{path} is {size} bytes, not the {entry['size']} in the manifest (size)")
        if binascii.hexlify(digest.digest()).decode() != entry["sha256"]:
            update_files.remove_file(self.root, staged)
            raise UpdateError(f"{path} does not match the manifest (hash)")

    def install(self, tag, manifest, entries):
        """Put the staged files in place and mark release tag pending (see update_files.install)."""
        update_files.install(self.root, tag, entries)

    def discard_staging(self):
        """Delete everything downloaded and not yet installed."""
        update_files.remove_tree(self.root, update_files.STAGING)

    def restart(self):
        """Restart the board."""
        self._reset()
