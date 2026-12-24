//! `matrixctl update cli` against a stub of the GitHub releases API, installing into a temporary file so that no test
//! replaces the test program itself. The stub serves a `.md5` file ahead of the archive, as a real release does.
//!
//! Releases are named `v999.0.0` (newer than any real one) and `v0.0.1` (older), so the tests hold whatever this
//! tool's own version is. The archives are `.tar.gz`, which is what Unix platforms ask for.
#![cfg(not(windows))]

use std::io::{BufRead, BufReader, Write};
use std::net::{TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};

use flate2::Compression;
use flate2::write::GzEncoder;
use matrix_core::save::Sleeper;
use matrixctl::cli::{Deps, run};
use matrixctl::cli_update::GithubInstaller;
use matrixctl::config_edit::Editor;
use sha2::{Digest, Sha256};

/// What the stub serves for one release.
#[derive(Clone)]
struct Release {
    tag: &'static str,
    /// The text of the tool inside the archive.
    program: &'static str,
    /// Whether the archive is listed at all (a release with no asset for this platform leaves it out).
    archive: bool,
    /// Whether a digest is listed for the archive at all (GitHub records none for a release made before mid-2025).
    digest_listed: bool,
    /// Whether the digest listed for the archive is the right one.
    digest_matches: bool,
    /// Whether the bytes served as the archive are an archive at all.
    archive_is_valid: bool,
}

impl Release {
    /// A good release `tag` whose tool prints `program`.
    fn good(tag: &'static str, program: &'static str) -> Self {
        Release {
            tag,
            program,
            archive: true,
            digest_listed: true,
            digest_matches: true,
            archive_is_valid: true,
        }
    }
}

/// The bytes of a `.tar.gz` that holds `program` as the file `matrixctl`.
fn archive_of(program: &str) -> Vec<u8> {
    let mut tar = tar::Builder::new(Vec::new());
    let mut header = tar::Header::new_gnu();
    header.set_size(program.len() as u64);
    header.set_mode(0o755);
    header.set_cksum();
    tar.append_data(&mut header, "matrixctl", program.as_bytes())
        .expect("write to memory");
    let tar = tar.into_inner().expect("finish the tar");
    let mut gz = GzEncoder::new(Vec::new(), Compression::default());
    gz.write_all(&tar).expect("write to memory");
    gz.finish().expect("finish the gzip")
}

/// The lower-case hex SHA-256 of `bytes`.
fn sha256(bytes: &[u8]) -> String {
    Sha256::digest(bytes)
        .iter()
        .map(|b| format!("{b:02x}"))
        .collect()
}

/// The target-triple name the crate looks for in an asset name; any platform name does for the stub, since the
/// crate matches the one it was built for, so the stub lists the names of every published target.
const TARGETS: [&str; 4] = [
    "aarch64-apple-darwin",
    "x86_64-apple-darwin",
    "aarch64-unknown-linux-gnu",
    "x86_64-unknown-linux-gnu",
];

/// The body the stub serves for the asset `name` of `release`, or `None` if there is none.
fn asset_bytes(release: &Release, name: &str) -> Option<Vec<u8>> {
    if name.ends_with(".md5") || name.ends_with(".sha") {
        return Some(b"checksum text, not a program\n".to_vec());
    }
    if !release.archive_is_valid {
        return Some(b"this is not an archive".to_vec());
    }
    Some(archive_of(release.program))
}

/// The JSON the GitHub API gives for `release`, with asset addresses on the stub at `base`.
fn release_json(base: &str, release: &Release) -> String {
    let mut assets = Vec::new();
    for target in TARGETS {
        let mut names = vec![
            format!("matrixctl-{target}.md5"),
            format!("matrixctl-{target}.sha"),
        ];
        if release.archive {
            names.push(format!("matrixctl-{target}.tar.gz"));
        }
        for name in names {
            let bytes = asset_bytes(release, &name).unwrap_or_default();
            let digest = if name.ends_with(".tar.gz") && !release.digest_matches {
                format!("sha256:{}", "0".repeat(64))
            } else {
                format!("sha256:{}", sha256(&bytes))
            };
            let digest = if name.ends_with(".tar.gz") && !release.digest_listed {
                String::new()
            } else {
                format!(r#","digest":"{digest}""#)
            };
            assets.push(format!(
                r#"{{"name":"{name}","url":"{base}/assets/{tag}/{name}"{digest}}}"#,
                tag = release.tag
            ));
        }
    }
    format!(
        r#"{{"tag_name":"{tag}","name":"{tag}","created_at":"2026-01-01T00:00:00Z","body":"","html_url":"{base}/r/{tag}","assets":[{assets}]}}"#,
        tag = release.tag,
        assets = assets.join(",")
    )
}

/// A stub of the GitHub releases API for `a1ecbr0wn/matrix`.
struct Github {
    base: String,
    /// The path of each request, in order.
    requests: Arc<Mutex<Vec<String>>>,
}

impl Github {
    /// Start a stub that serves `releases`, newest first.
    fn start(releases: Vec<Release>) -> Github {
        let listener = TcpListener::bind("127.0.0.1:0").expect("bind");
        let base = format!("http://{}", listener.local_addr().expect("address"));
        let requests = Arc::new(Mutex::new(Vec::new()));
        let log = Arc::clone(&requests);
        let served_base = base.clone();
        std::thread::spawn(move || {
            for stream in listener.incoming().flatten() {
                serve(stream, &served_base, &releases, &log);
            }
        });
        Github { base, requests }
    }

    /// The paths asked for so far.
    fn requests(&self) -> Vec<String> {
        self.requests.lock().expect("lock").clone()
    }
}

/// Answer one request on `stream` from `releases`.
fn serve(stream: TcpStream, base: &str, releases: &[Release], log: &Mutex<Vec<String>>) {
    let mut reader = BufReader::new(&stream);
    let mut line = String::new();
    if reader.read_line(&mut line).is_err() {
        return;
    }
    // Read and drop the headers.
    loop {
        let mut header = String::new();
        match reader.read_line(&mut header) {
            Ok(0) | Err(_) => break,
            Ok(_) if header == "\r\n" => break,
            Ok(_) => {}
        }
    }
    let path = line.split_whitespace().nth(1).unwrap_or("").to_string();
    log.lock().expect("lock").push(path.clone());
    let route = path.split('?').next().unwrap_or("");
    let prefix = "/repos/a1ecbr0wn/matrix/releases";
    let (status, content_type, body): (u16, &str, Vec<u8>) = if route == prefix {
        let all: Vec<String> = releases.iter().map(|r| release_json(base, r)).collect();
        (
            200,
            "application/json",
            format!("[{}]", all.join(",")).into_bytes(),
        )
    } else if let Some(tag) = route.strip_prefix(&format!("{prefix}/tags/")) {
        match releases.iter().find(|r| r.tag == tag) {
            Some(release) => (
                200,
                "application/json",
                release_json(base, release).into_bytes(),
            ),
            None => (
                404,
                "application/json",
                br#"{"message":"Not Found"}"#.to_vec(),
            ),
        }
    } else if let Some(rest) = route.strip_prefix("/assets/") {
        let mut parts = rest.splitn(2, '/');
        let (tag, name) = (parts.next().unwrap_or(""), parts.next().unwrap_or(""));
        match releases
            .iter()
            .find(|r| r.tag == tag)
            .and_then(|r| asset_bytes(r, name))
        {
            Some(bytes) => (200, "application/octet-stream", bytes),
            None => (404, "text/plain", b"no such asset".to_vec()),
        }
    } else {
        (404, "text/plain", b"not found".to_vec())
    };
    let mut stream = stream;
    let _ = write!(
        stream,
        "HTTP/1.1 {status} X\r\nContent-Type: {content_type}\r\nContent-Length: {}\r\nConnection: close\r\n\r\n",
        body.len()
    );
    let _ = stream.write_all(&body);
}

struct NoSleep;
impl Sleeper for NoSleep {
    fn sleep(&self, _: std::time::Duration) {}
    fn now(&self) -> std::time::Duration {
        std::time::Duration::ZERO
    }
}

struct NoEditor;
impl Editor for NoEditor {
    fn edit(&self, _: &str) -> Result<String, matrixctl::error::Error> {
        Ok(String::new())
    }
}

/// Dependencies with no settings file and no board, and an installer that reads `github` and replaces `target`.
fn deps(github: &Github, target: &Path) -> Deps {
    Deps {
        env: Box::new(|_| None),
        settings_file: Ok(None),
        run_command: Box::new(|_, _| Err("no commands in tests".into())),
        sleeper: Box::new(NoSleep),
        editor: Box::new(NoEditor),
        browse: Box::new(Vec::new),
        keep_going: Box::new(|| false),
        ask_claude: Box::new(|_| Err("no Claude Code in tests".into())),
        job_system: None,
        this_program: Err("no program in tests".into()),
        run_program: Box::new(|_| Err("no programs in tests".into())),
        installer: Box::new(GithubInstaller::new(
            Some(github.base.clone()),
            Some(target.to_path_buf()),
        )),
    }
}

/// A temporary directory holding a stand-in for the installed tool that says `old`.
fn installed() -> (tempfile::TempDir, PathBuf) {
    let dir = tempfile::tempdir().expect("temporary directory");
    let path = dir.path().join("matrixctl");
    std::fs::write(&path, "old").expect("write the stand-in");
    (dir, path)
}

/// Run `matrixctl` with `args` and return the exit code, what it printed and what it wrote to stderr.
fn go(deps: &Deps, args: &[&str]) -> (u8, String, String) {
    let mut all = vec!["matrixctl"];
    all.extend_from_slice(args);
    let (mut out, mut err) = (Vec::new(), Vec::new());
    let code = run(all, deps, &mut out, &mut err);
    (
        code,
        String::from_utf8(out).expect("text"),
        String::from_utf8(err).expect("text"),
    )
}

/// The text of the tool at `path`.
fn program(path: &Path) -> String {
    std::fs::read_to_string(path).expect("read the installed file")
}

/// This tool's own release, as a tag.
fn own() -> String {
    format!("v{}", env!("CARGO_PKG_VERSION"))
}

#[test]
fn the_latest_release_replaces_the_tool_with_the_archive_and_not_the_checksum_file() {
    let github = Github::start(vec![
        Release::good("v999.0.0", "new program"),
        Release::good("v0.0.1", "ancient program"),
    ]);
    let (_dir, path) = installed();
    let (code, out, err) = go(&deps(&github, &path), &["update", "cli"]);
    assert_eq!((code, err.as_str()), (0, ""));
    assert_eq!(out, format!("matrixctl updated: {} -> v999.0.0\n", own()));
    assert_eq!(program(&path), "new program");
}

#[test]
fn json_output_names_both_releases() {
    let github = Github::start(vec![Release::good("v999.0.0", "new program")]);
    let (_dir, path) = installed();
    let (code, out, _) = go(&deps(&github, &path), &["--json", "update", "cli"]);
    assert_eq!(code, 0);
    assert_eq!(
        out,
        format!(
            "{{\"cli\":{{\"from\":\"{}\",\"result\":\"updated\",\"to\":\"v999.0.0\"}}}}\n",
            own()
        )
    );
}

#[test]
fn a_tool_that_is_at_the_latest_release_is_left_alone() {
    let github = Github::start(vec![Release::good("v0.0.1", "ancient program")]);
    let (_dir, path) = installed();
    let (code, out, _) = go(&deps(&github, &path), &["update", "cli"]);
    assert_eq!(code, 0);
    assert_eq!(out, format!("matrixctl is up to date: {}\n", own()));
    assert_eq!(program(&path), "old");
}

#[test]
fn a_named_older_release_is_installed_as_a_downgrade() {
    let github = Github::start(vec![
        Release::good("v999.0.0", "new program"),
        Release::good("v0.0.1", "ancient program"),
    ]);
    let (_dir, path) = installed();
    let (code, out, _) = go(&deps(&github, &path), &["update", "cli", "v0.0.1"]);
    assert_eq!(code, 0);
    assert_eq!(out, format!("matrixctl downgraded: {} -> v0.0.1\n", own()));
    assert_eq!(program(&path), "ancient program");
    // The release is asked for by its tag; the list of releases is not needed.
    assert!(github.requests().iter().all(|p| !p.ends_with("/releases")));
}

#[test]
fn a_release_can_be_named_without_the_v() {
    let github = Github::start(vec![Release::good("v999.0.0", "new program")]);
    let (_dir, path) = installed();
    let (code, out, _) = go(&deps(&github, &path), &["update", "cli", "999.0.0"]);
    assert_eq!(code, 0);
    assert_eq!(out, format!("matrixctl updated: {} -> v999.0.0\n", own()));
}

#[test]
fn naming_the_release_the_tool_is_at_changes_nothing_and_asks_for_nothing() {
    let github = Github::start(vec![Release::good("v999.0.0", "new program")]);
    let (_dir, path) = installed();
    let own = own();
    let (code, out, _) = go(&deps(&github, &path), &["update", "cli", &own]);
    assert_eq!(code, 0);
    assert_eq!(out, format!("matrixctl is up to date: {own}\n"));
    assert_eq!(program(&path), "old");
    assert!(github.requests().is_empty());
}

#[test]
fn a_release_that_does_not_exist_is_an_error_and_leaves_the_tool_alone() {
    let github = Github::start(vec![Release::good("v999.0.0", "new program")]);
    let (_dir, path) = installed();
    let (code, out, err) = go(&deps(&github, &path), &["update", "cli", "v998.0.0"]);
    assert_eq!((code, out.as_str()), (1, ""));
    assert!(err.starts_with("error: cannot update matrixctl: "), "{err}");
    assert_eq!(program(&path), "old");
}

#[test]
fn a_digest_that_does_not_match_the_download_is_refused() {
    let mut bad = Release::good("v999.0.0", "tampered program");
    bad.digest_matches = false;
    let github = Github::start(vec![bad]);
    let (_dir, path) = installed();
    let (code, out, err) = go(&deps(&github, &path), &["update", "cli"]);
    assert_eq!((code, out.as_str()), (1, ""));
    assert!(err.contains("checksum mismatch"), "{err}");
    assert_eq!(program(&path), "old");
}

#[test]
fn an_archive_with_no_recorded_digest_is_refused_and_not_installed_unchecked() {
    let mut old = Release::good("v999.0.0", "unchecked program");
    old.digest_listed = false;
    let github = Github::start(vec![old]);
    let (_dir, path) = installed();
    let (code, out, err) = go(&deps(&github, &path), &["update", "cli"]);
    assert_eq!((code, out.as_str()), (1, ""));
    assert_eq!(
        err,
        "error: release v999.0.0 records no digest for its archive, so the download cannot be checked; not installing\n"
    );
    assert_eq!(program(&path), "old");
}

#[test]
fn a_release_with_no_archive_for_this_platform_is_an_error() {
    let mut none = Release::good("v999.0.0", "new program");
    none.archive = false;
    let github = Github::start(vec![none]);
    let (_dir, path) = installed();
    let (code, _, err) = go(&deps(&github, &path), &["update", "cli"]);
    assert_eq!(code, 1);
    assert_eq!(
        err,
        "error: release v999.0.0 has no archive for this platform\n"
    );
    assert_eq!(program(&path), "old");
}

#[test]
fn a_download_that_is_not_an_archive_is_an_error() {
    let mut broken = Release::good("v999.0.0", "new program");
    broken.archive_is_valid = false;
    let github = Github::start(vec![broken]);
    let (_dir, path) = installed();
    let (code, _, err) = go(&deps(&github, &path), &["update", "cli"]);
    assert_eq!(code, 1);
    assert!(
        err.contains("Could not find the required path in the archive"),
        "{err}"
    );
    assert_eq!(program(&path), "old");
}

#[test]
fn text_that_is_not_a_release_is_refused_without_a_request() {
    let github = Github::start(vec![Release::good("v999.0.0", "new program")]);
    let (_dir, path) = installed();
    for text in ["latest", "v1.2", "../../etc", "v1.2.3/x"] {
        let (code, out, err) = go(&deps(&github, &path), &["update", "cli", text]);
        assert_eq!((code, out.as_str()), (1, ""), "{text}");
        assert_eq!(
            err,
            format!("error: {text} is not a release such as v0.5.0\n")
        );
    }
    assert!(github.requests().is_empty());
    assert_eq!(program(&path), "old");
}

#[test]
fn it_works_with_no_board_or_settings_and_prints_no_board_note() {
    let github = Github::start(vec![Release::good("v999.0.0", "new program")]);
    let (_dir, path) = installed();
    // No --url, no token, no settings file and no boards on the network: the command still works.
    let (code, _, err) = go(&deps(&github, &path), &["update", "cli"]);
    assert_eq!((code, err.as_str()), (0, ""));
}

#[test]
fn an_empty_release_list_is_an_error() {
    let github = Github::start(Vec::new());
    let (_dir, path) = installed();
    let (code, _, err) = go(&deps(&github, &path), &["update", "cli"]);
    assert_eq!(code, 1);
    assert_eq!(err, "error: no release of matrixctl was found\n");
}
