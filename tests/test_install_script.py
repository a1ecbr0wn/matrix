"""Tests for install.sh, run against a local HTTP server that serves a release the way GitHub does: /releases/latest
redirects to the page of the latest tag, and the archive and its .sha file are under /releases/download/<tag>/."""

import hashlib
import io
import os
import shutil
import subprocess
import tarfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "install.sh"
REPO = "a1ecbr0wn/matrix"
LATEST = "v9.9.9"

pytestmark = pytest.mark.skipif(
    shutil.which("sh") is None or shutil.which("curl") is None or shutil.which("tar") is None,
    reason="install.sh needs sh, curl and tar",
)


def archive_of(program):
    """The bytes of a .tar.gz holding `program` as the executable file matrixctl.

    `program` is the file's text, stored with mode 0755. Returns the gzipped tar as bytes.
    """
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        data = program.encode()
        info = tarfile.TarInfo("matrixctl")
        info.size = len(data)
        info.mode = 0o755
        tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def program(version):
    """A stand-in matrixctl that prints its version.

    Returns the text of a POSIX sh script that prints "matrixctl <version>" and exits 0.
    """
    return f"#!/bin/sh\necho 'matrixctl {version}'\n"


class Site:
    """A local stand-in for github.com serving releases, with the paths asked for recorded.

    Serves on a free port of 127.0.0.1 from a daemon thread. Attributes: `url` is the base URL, `releases` maps a
    tag to (archive bytes, .sha file text), and `paths` lists every request path received, in order. Only
    /releases/latest (a 302 to the tag page of LATEST), tag pages (200, empty body) and the archive and .sha files
    of a published release, for any target, are served; anything else gets a 404. Call close() when finished.
    """

    def __init__(self):
        """Start an empty server; add() publishes releases to it."""
        self.releases = {}  # tag -> (archive bytes, text of the .sha file)
        self.paths = []
        site = self

        class Handler(BaseHTTPRequestHandler):
            """Answers requests for the paths described on Site."""

            def log_message(self, *args):
                """Silence the default request log."""

            def answer(self, send_body):
                """Answer one request, recording its path; send_body is False for HEAD, so only headers go out."""
                site.paths.append(self.path)
                latest_path = f"/{REPO}/releases/latest"
                tag_page = f"/{REPO}/releases/tag/"
                download = f"/{REPO}/releases/download/"
                if self.path == latest_path:
                    self.send_response(302)
                    self.send_header("Location", f"{tag_page}{LATEST}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if self.path.startswith(tag_page):
                    self.send_response(200)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if self.path.startswith(download):
                    tag, _, name = self.path[len(download) :].partition("/")
                    release = site.releases.get(tag)
                    if release is not None and name.startswith("matrixctl-") and name.endswith(".tar.gz"):
                        body = release[0]
                    elif release is not None and name.startswith("matrixctl-") and name.endswith(".sha"):
                        body = release[1].encode()
                    else:
                        self.send_response(404)
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    if send_body:
                        self.wfile.write(body)
                    return
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_GET(self):
                """Answer a GET request, with its body."""
                self.answer(True)

            def do_HEAD(self):
                """Answer a HEAD request, with headers only."""
                self.answer(False)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def add(self, tag, version=None, checksum=None, text=None):
        """Publish release `tag` whose tool prints `version`; `checksum` overrides the .sha file's hash.

        `version` defaults to `tag` without its leading v, and `text` replaces the tool's whole text. The same archive
        is served for every target, and the .sha text has the form "<hash>  <archive name>", as GitHub's checksum
        files do.
        """
        archive = archive_of(text or program(version or tag.lstrip("v")))
        digest = checksum or hashlib.sha256(archive).hexdigest()
        self.releases[tag] = (archive, f"{digest}  matrixctl.tar.gz\n")

    def close(self):
        """Shut down the server and close its listening socket."""
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def site():
    site = Site()
    site.add(LATEST)
    site.add("v0.5.0")
    yield site
    site.close()


def install(site, tmp_path, *args, env=None, path=None):
    """Run install.sh into tmp_path/bin against `site`; return the completed process.

    `args` are the script's arguments. `env` entries are added to the default environment, which sets PATH,
    HOME (tmp_path/home), MATRIXCTL_BASE_URL and MATRIXCTL_INSTALL_DIR (tmp_path/bin); an entry whose value is
    None removes that variable. A non-empty `path` replaces PATH. Returns a subprocess.CompletedProcess with text stdout and stderr. Raises
    subprocess.TimeoutExpired after 60 seconds.
    """
    full = {
        "PATH": path or os.environ["PATH"],
        "HOME": str(tmp_path / "home"),
        "MATRIXCTL_BASE_URL": site.url,
        "MATRIXCTL_INSTALL_DIR": str(tmp_path / "bin"),
    }
    full.update(env or {})
    full = {name: value for name, value in full.items() if value is not None}
    return subprocess.run(["sh", str(SCRIPT), *args], check=False, env=full, capture_output=True, text=True, timeout=60)


def installed(tmp_path):
    """Return the path where install() puts matrixctl under tmp_path/bin."""
    return tmp_path / "bin" / "matrixctl"


def test_the_latest_release_is_installed_and_runs(site, tmp_path):
    result = install(site, tmp_path)
    assert result.returncode == 0, result.stderr
    assert f"matrixctl {LATEST} installed to {installed(tmp_path)}" in result.stdout
    assert installed(tmp_path).stat().st_mode & 0o111
    out = subprocess.run([str(installed(tmp_path))], capture_output=True, text=True, check=True).stdout
    assert out == "matrixctl 9.9.9\n"


@pytest.mark.parametrize("given", ["v0.5.0", "0.5.0"])
def test_a_named_release_is_installed_with_or_without_the_v(site, tmp_path, given):
    result = install(site, tmp_path, given)
    assert result.returncode == 0, result.stderr
    assert "matrixctl v0.5.0 installed" in result.stdout
    assert (
        subprocess.run([str(installed(tmp_path))], check=False, capture_output=True, text=True).stdout
        == "matrixctl 0.5.0\n"
    )
    assert not any(path.endswith("/releases/latest") for path in site.paths)


def test_the_release_can_come_from_the_environment(site, tmp_path):
    result = install(site, tmp_path, env={"MATRIXCTL_VERSION": "v0.5.0"})
    assert result.returncode == 0, result.stderr
    assert "matrixctl v0.5.0 installed" in result.stdout


def test_an_existing_matrixctl_is_replaced(site, tmp_path):
    (tmp_path / "bin").mkdir()
    installed(tmp_path).write_text("old")
    result = install(site, tmp_path)
    assert result.returncode == 0, result.stderr
    assert "matrixctl 9.9.9" in installed(tmp_path).read_text()
    assert sorted(p.name for p in (tmp_path / "bin").iterdir()) == ["matrixctl"]


def test_the_default_directory_is_under_home(site, tmp_path):
    result = install(site, tmp_path, env={"MATRIXCTL_INSTALL_DIR": None})
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "home" / ".local" / "bin" / "matrixctl").is_file()


def test_a_download_that_does_not_match_its_checksum_installs_nothing(site, tmp_path):
    site.add("v0.6.0", checksum="0" * 64)
    (tmp_path / "bin").mkdir()
    installed(tmp_path).write_text("old")
    result = install(site, tmp_path, "v0.6.0")
    assert result.returncode == 1
    assert "does not match its checksum; nothing was installed" in result.stderr
    assert installed(tmp_path).read_text() == "old"
    assert [p.name for p in (tmp_path / "bin").iterdir()] == ["matrixctl"]


def test_a_checksum_file_that_holds_no_hash_installs_nothing(site, tmp_path):
    site.add("v0.6.0", checksum="not-a-hash")
    result = install(site, tmp_path, "v0.6.0")
    assert result.returncode == 1
    assert "does not hold a SHA-256" in result.stderr
    assert not installed(tmp_path).exists()


def test_a_release_that_does_not_exist_is_an_error(site, tmp_path):
    result = install(site, tmp_path, "v8.8.8")
    assert result.returncode == 1
    assert "could not download" in result.stderr
    assert not installed(tmp_path).exists()


@pytest.mark.parametrize(
    "given",
    ["latest", "v1.2", "v1.2.3-rc1", "../../etc", "v1.2.3/x", "1.2.3 ", "v1.2.3\nv9.9.9", "v1.2.3\n", "vv1.2.3"],
)
def test_text_that_is_not_a_release_is_refused_before_anything_is_downloaded(site, tmp_path, given):
    result = install(site, tmp_path, given)
    assert result.returncode == 1
    assert "is not a release such as v0.5.0" in result.stderr
    assert site.paths == []
    assert not (tmp_path / "bin").exists()


def test_an_option_that_is_not_known_is_refused(site, tmp_path):
    result = install(site, tmp_path, "-x")
    assert (result.returncode, "unknown option" in result.stderr, site.paths) == (1, True, [])


@pytest.mark.parametrize("base", ["http://example.com", "ftp://127.0.0.1", "https", "http://127.0.0.1.evil.com/x"])
def test_plain_http_is_only_for_an_address_on_this_machine(site, tmp_path, base):
    result = install(site, tmp_path, env={"MATRIXCTL_BASE_URL": base})
    assert result.returncode == 1
    assert "MATRIXCTL_BASE_URL must be an https:// address" in result.stderr
    assert not (tmp_path / "bin").exists()


@pytest.mark.parametrize("repo", ["a b/c", "nothing", "a/b/c", "/a", "a/", "a/../b", "a/b;rm"])
def test_a_repository_must_be_owner_and_name(site, tmp_path, repo):
    result = install(site, tmp_path, env={"MATRIXCTL_REPO": repo})
    assert result.returncode == 1
    assert "MATRIXCTL_REPO must be a GitHub repository" in result.stderr
    assert site.paths == []


def test_too_many_arguments_are_refused(site, tmp_path):
    result = install(site, tmp_path, "v0.5.0", "v0.6.0")
    assert (result.returncode, "too many arguments" in result.stderr) == (1, True)


def test_help_prints_the_usage_and_installs_nothing(site, tmp_path):
    result = install(site, tmp_path, "--help")
    assert result.returncode == 0
    assert result.stdout.startswith("Usage: install.sh [VERSION]")
    assert site.paths == []


def fake_uname(tmp_path, system, machine):
    """A PATH that starts with a directory whose `uname` reports `system` and `machine`.

    Writes an executable `uname` into tmp_path/fake, reusing that directory, which answers `-s` with `system` and
    `-m` with `machine` and prints nothing for other arguments. Returns that directory joined to the current PATH
    with os.pathsep.
    """
    bin_dir = tmp_path / "fake"
    bin_dir.mkdir(exist_ok=True)
    script = bin_dir / "uname"
    script.write_text(f'#!/bin/sh\ncase "$1" in -s) echo {system} ;; -m) echo {machine} ;; esac\n')
    script.chmod(0o755)
    return f"{bin_dir}{os.pathsep}{os.environ['PATH']}"


@pytest.mark.parametrize(
    ("system", "machine", "named"),
    [
        ("FreeBSD", "x86_64", "FreeBSD"),
        ("MINGW64_NT-10.0", "x86_64", "MINGW64_NT-10.0"),
        ("Linux", "riscv64", "riscv64"),
    ],
)
def test_a_platform_with_no_release_is_refused_and_named(site, tmp_path, system, machine, named):
    result = install(site, tmp_path, path=fake_uname(tmp_path, system, machine))
    assert result.returncode == 1
    assert f"there is no release for {named}" in result.stderr
    assert site.paths == []


@pytest.mark.parametrize(
    ("system", "machine", "triple"),
    [
        ("Linux", "x86_64", "x86_64-unknown-linux-gnu"),
        ("Linux", "aarch64", "aarch64-unknown-linux-gnu"),
        ("Linux", "arm64", "aarch64-unknown-linux-gnu"),
        ("Linux", "amd64", "x86_64-unknown-linux-gnu"),
        ("Darwin", "x86_64", "x86_64-apple-darwin"),
        ("Darwin", "arm64", "aarch64-apple-darwin"),
    ],
)
def test_the_archive_asked_for_is_the_target_triple_uname_gives(site, tmp_path, system, machine, triple):
    result = install(site, tmp_path, "v0.5.0", path=fake_uname(tmp_path, system, machine))
    assert result.returncode == 0, result.stderr
    asked = [p for p in site.paths if "/releases/download/" in p]
    assert asked == [
        f"/{REPO}/releases/download/v0.5.0/matrixctl-{triple}.tar.gz",
        f"/{REPO}/releases/download/v0.5.0/matrixctl-{triple}.sha",
    ]


def test_a_musl_system_is_refused(site, tmp_path):
    # `ls /lib/ld-musl-*` is how the script spots musl; a stand-in that succeeds makes this machine look like one.
    bin_dir = tmp_path / "fake"
    bin_dir.mkdir()
    (bin_dir / "ls").write_text("#!/bin/sh\nexit 0\n")
    (bin_dir / "ls").chmod(0o755)
    path = fake_uname(tmp_path, "Linux", "x86_64")
    result = install(site, tmp_path, path=path)
    assert result.returncode == 1
    assert "no release for musl-based Linux" in result.stderr
    assert site.paths == []


def test_a_directory_that_is_not_on_the_path_gets_a_hint(site, tmp_path):
    result = install(site, tmp_path)
    assert result.returncode == 0
    assert f"{tmp_path / 'bin'} is not on your PATH" in result.stdout
    assert 'export PATH="' in result.stdout


def test_a_directory_on_the_path_gets_no_hint(site, tmp_path):
    path = f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}"
    result = install(site, tmp_path, path=path)
    assert result.returncode == 0
    assert "is not on your PATH" not in result.stdout


def test_a_missing_tool_is_named(site, tmp_path):
    # A PATH holding only the tools the script itself needs, without curl.
    bin_dir = tmp_path / "tools"
    bin_dir.mkdir()
    for tool in ["tar", "uname", "mktemp", "mv", "cp", "chmod", "awk", "grep", "cat", "rm", "mkdir", "printf", "sh"]:
        found = shutil.which(tool)
        if found:
            (bin_dir / tool).symlink_to(found)
    result = install(site, tmp_path, path=str(bin_dir))
    assert result.returncode == 1
    assert "curl is needed and was not found" in result.stderr


def test_the_function_definitions_alone_run_nothing(tmp_path):
    # Only the start of the script arrives, up to the definition of main: nothing is run.
    text = SCRIPT.read_text()
    cut = text[: text.index("main() {")]
    result = subprocess.run(
        ["sh"], check=False, input=cut, capture_output=True, text=True, env={"PATH": os.environ["PATH"]}
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")


@pytest.mark.parametrize("tenth", range(1, 10))
def test_a_script_cut_short_anywhere_installs_nothing(site, tmp_path, tenth):
    text = SCRIPT.read_text()
    cut = text[: len(text) * tenth // 10]
    env = {"PATH": os.environ["PATH"], "MATRIXCTL_BASE_URL": site.url, "MATRIXCTL_INSTALL_DIR": str(tmp_path / "bin")}
    result = subprocess.run(["sh"], check=False, input=cut, capture_output=True, text=True, env=env, timeout=60)
    assert result.stdout == ""
    assert site.paths == []
    assert not (tmp_path / "bin").exists()


def test_a_tool_that_does_not_run_gets_a_warning_but_is_installed(site, tmp_path):
    site.add("v0.7.0", text="#!/bin/sh\nexit 1\n")
    result = install(site, tmp_path, "v0.7.0")
    assert result.returncode == 0
    assert "the installed matrixctl did not run" in result.stderr
    assert installed(tmp_path).is_file()


def test_with_no_home_an_install_directory_is_needed(site, tmp_path):
    result = install(site, tmp_path, env={"HOME": None, "MATRIXCTL_INSTALL_DIR": None})
    assert result.returncode == 1
    assert "HOME is not set; set MATRIXCTL_INSTALL_DIR" in result.stderr
    assert site.paths == []


def test_nothing_is_left_behind_when_the_new_file_cannot_replace_the_old(site, tmp_path):
    # A directory named matrixctl is refused, because mv would move the new file inside it and report success.
    (tmp_path / "bin" / "matrixctl").mkdir(parents=True)
    result = install(site, tmp_path)
    assert result.returncode == 1
    assert sorted(p.name for p in (tmp_path / "bin").iterdir()) == ["matrixctl"]
