# Puts the previous release back when a new one does not start. boot.py calls begin_boot from here before anything
# else of the board code runs, so this module imports only the standard library. It is not part of any release: the
# manifest lists boot.py, code.py and matrix_apps/ only, so a release that breaks the board code cannot break its own
# rollback. Copy this file to the board by hand; no update installs it.
import os

STAGING = "update/staging"
PREVIOUS = "previous"
PENDING = "update/pending"
BOOTS = "update/boots"
REJECTED = "update/rejected"
NEW_FILES = "update/new_files"
INSTALLING = "update/installing"
VERSION = "VERSION"
# How many boots a new release gets to confirm itself before the board goes back to the previous one.
MAX_BOOTS = 2
_DIRECTORY = 0x4000


def _abs(root, path):
    """The full path of a board path (such as "matrix_apps/core/scroll.py") under root, which is "" on the board."""
    return f"{root}/{path}"


def _parent(path):
    """The directory part of a path, or "" for a path with none."""
    return path.rsplit("/", 1)[0] if "/" in path else ""


def exists(root, path):
    """Whether a file or directory is at path."""
    try:
        os.stat(_abs(root, path))
    except OSError:
        return False
    return True


def _is_directory(root, path):
    """Whether path is a directory."""
    return bool(os.stat(_abs(root, path))[0] & _DIRECTORY)


def makedirs(root, directory):
    """Create directory and the ones above it that are missing; "" is the root, which is always there."""
    built = ""
    for part in directory.split("/") if directory else []:
        built = f"{built}/{part}" if built else part
        if not exists(root, built):
            os.mkdir(_abs(root, built))


def read_text(root, path):
    """The text of a file with the whitespace at its ends removed, or None if it is not there."""
    try:
        with open(_abs(root, path), "r") as f:
            return f.read().strip()
    except OSError:
        return None


def write_text(root, path, text):
    """Write text to a file, making the directories above it."""
    makedirs(root, _parent(path))
    with open(_abs(root, path), "w") as f:
        f.write(text)


def remove_file(root, path):
    """Remove a file; nothing happens if it is not there."""
    if exists(root, path):
        os.remove(_abs(root, path))


def remove_tree(root, path):
    """Remove a file, or a directory and everything in it; nothing happens if it is not there."""
    if not exists(root, path):
        return
    if _is_directory(root, path):
        for name in os.listdir(_abs(root, path)):
            remove_tree(root, f"{path}/{name}")
        os.rmdir(_abs(root, path))
    else:
        os.remove(_abs(root, path))


def files_under(root, directory):
    """The paths, relative to directory, of every file below it; [] if it is not there."""
    if not exists(root, directory):
        return []
    found = []
    for name in os.listdir(_abs(root, directory)):
        full = f"{directory}/{name}"
        if _is_directory(root, full):
            found.extend(f"{name}/{rest}" for rest in files_under(root, full))
        else:
            found.append(name)
    return found


def move(root, source, target):
    """Rename source to target, making the directories above target and replacing a file already there."""
    makedirs(root, _parent(target))
    remove_file(root, target)
    os.rename(_abs(root, source), _abs(root, target))


def sync():
    """Write cached data to the flash where the board can, so a restart or power cut straight after loses nothing."""
    if hasattr(os, "sync"):
        os.sync()


def is_pending(root):
    """Whether a release has been installed and has not yet confirmed itself."""
    return read_text(root, PENDING) is not None


def roll_back(root, reject=True):
    """Put the previous release's files back, remove the files the pending release added, and clear the pending
    state with its boot count, new-file list and INSTALLING mark. With reject, the pending release's tag is written
    to REJECTED so it is not tried again.

    The order is chosen so that a power cut at any point leaves a state this function finishes on the next boot:
    the files go back first, the tag is recorded, and the pending mark, which is what makes the next boot repeat the
    rollback, is cleared last.
    """
    tag = read_text(root, PENDING)
    for path in files_under(root, PREVIOUS):
        move(root, f"{PREVIOUS}/{path}", path)
    for path in (read_text(root, NEW_FILES) or "").split("\n"):
        if path:
            remove_file(root, path)
    sync()
    if reject and tag:
        write_text(root, REJECTED, tag)
        sync()
    for path in (PREVIOUS, STAGING):
        remove_tree(root, path)
    for path in (BOOTS, NEW_FILES, INSTALLING, PENDING):
        remove_file(root, path)
    sync()


def begin_boot(root):
    """Count this boot against a release that has not confirmed itself; call it first thing in boot.py.

    Returns "none" when no release is pending, "trying" when it is pending and has boots left, and "rolled_back"
    when the previous release has been put back. A release gets MAX_BOOTS boots: the first MAX_BOOTS boots return
    "trying", and the next one rolls back and rejects the release. An install that was cut short (INSTALLING is
    still there) is rolled back at once and is not rejected, since the release itself was never at fault.
    """
    if exists(root, INSTALLING):
        roll_back(root, reject=False)
        return "rolled_back"
    if not is_pending(root):
        return "none"
    try:
        boots = int(read_text(root, BOOTS) or "0") + 1
    except ValueError:
        boots = MAX_BOOTS + 1
    if boots > MAX_BOOTS:
        roll_back(root)
        return "rolled_back"
    write_text(root, BOOTS, str(boots))
    return "trying"
