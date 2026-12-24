//! Each command against a stub HTTP server that answers with the shared API fixtures.

use std::io::{BufRead, BufReader, Read, Write};
use std::net::{TcpListener, TcpStream};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use matrix_core::client::{Transport, UreqTransport};
use matrix_core::save::Sleeper;
use matrixctl::cli::{Deps, run};
use matrixctl::cli_update::GithubInstaller;
use matrixctl::config_edit::Editor;
use matrixctl::discover::Board;

macro_rules! fixture {
    ($name:literal) => {
        include_str!(concat!(
            env!("CARGO_MANIFEST_DIR"),
            "/../tests/fixtures/api_v1/",
            $name,
            ".json"
        ))
    };
}

#[derive(Debug, Clone)]
struct Req {
    method: String,
    path: String,
    auth: String,
    body: String,
}

type Handler = Box<dyn Fn(&Req) -> (u16, String) + Send>;

struct Stub {
    url: String,
    requests: Arc<Mutex<Vec<Req>>>,
}

impl Stub {
    fn start(handler: Handler) -> Stub {
        Stub::start_as(None, handler)
    }

    /// A board that names the release it runs, `release`, on every answer except a 401 (as the real one does).
    fn start_as(release: Option<&str>, handler: Handler) -> Stub {
        let release = release.map(str::to_string);
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let url = format!("http://{}", listener.local_addr().unwrap());
        let requests = Arc::new(Mutex::new(Vec::new()));
        let log = Arc::clone(&requests);
        std::thread::spawn(move || {
            for stream in listener.incoming().flatten() {
                if let Some(req) = read_request(&stream) {
                    let (status, body) = handler(&req);
                    log.lock().unwrap().push(req);
                    let header = match &release {
                        Some(tag) if status != 401 => format!("X-Matrix-Release: {tag}\r\n"),
                        _ => String::new(),
                    };
                    let mut stream = stream;
                    let _ = write!(
                        stream,
                        "HTTP/1.1 {status} X\r\nContent-Type: application/json\r\n{header}Content-Length: {}\r\nConnection: close\r\n\r\n{body}",
                        body.len()
                    );
                }
            }
        });
        Stub { url, requests }
    }

    fn requests(&self) -> Vec<String> {
        self.requests
            .lock()
            .unwrap()
            .iter()
            .map(|r| format!("{} {}", r.method, r.path))
            .collect()
    }

    fn body_of(&self, method: &str) -> String {
        let all = self.requests.lock().unwrap();
        all.iter()
            .rev()
            .find(|r| r.method == method)
            .map(|r| r.body.clone())
            .unwrap_or_default()
    }
}

fn read_request(stream: &TcpStream) -> Option<Req> {
    let mut reader = BufReader::new(stream);
    let mut line = String::new();
    reader.read_line(&mut line).ok()?;
    let mut parts = line.split_whitespace();
    let (method, path) = (parts.next()?.to_string(), parts.next()?.to_string());
    let (mut auth, mut length) = (String::new(), 0usize);
    loop {
        let mut header = String::new();
        reader.read_line(&mut header).ok()?;
        let header = header.trim_end();
        if header.is_empty() {
            break;
        }
        if let Some((name, value)) = header.split_once(':') {
            match name.to_ascii_lowercase().as_str() {
                "authorization" => auth = value.trim().to_string(),
                "content-length" => length = value.trim().parse().ok()?,
                _ => {}
            }
        }
    }
    let mut body = vec![0; length];
    reader.read_exact(&mut body).ok()?;
    Some(Req {
        method,
        path,
        auth,
        body: String::from_utf8(body).ok()?,
    })
}

/// The ordinary board: every endpoint answers with its fixture. `extra` can take a request first.
fn board(extra: impl Fn(&Req) -> Option<(u16, String)> + Send + 'static) -> Handler {
    Box::new(move |req| {
        if req.auth != "Bearer sekret-token-0123456789" {
            return (401, String::new());
        }
        if let Some(answer) = extra(req) {
            return answer;
        }
        let path = req.path.split('?').next().unwrap_or("");
        let body = match (req.method.as_str(), path) {
            ("GET", "/versions") => fixture!("versions"),
            ("GET", "/v1/status") => fixture!("status"),
            ("GET", "/v1/config") => fixture!("config_masked"),
            ("POST", "/v1/config/validate") => fixture!("validate_ok"),
            ("PUT", "/v1/config") => fixture!("put_ok"),
            ("PUT", "/v1/claude-usage") => fixture!("claude_usage_ok"),
            ("POST", "/v1/reload") => return (202, fixture!("reload").into()),
            ("POST", "/v1/reboot") => return (202, fixture!("reboot").into()),
            ("POST", "/v1/update/check" | "/v1/update/apply") => {
                return (202, fixture!("update_requested").into());
            }
            ("GET", "/v1/log") => fixture!("log"),
            _ => return (404, fixture!("not_found_404").into()),
        };
        (200, body.to_string())
    })
}

struct NoSleep;
impl Sleeper for NoSleep {
    fn sleep(&self, _: Duration) {}
    fn now(&self) -> Duration {
        Duration::ZERO
    }
}

struct ScriptedEditor(String);
impl Editor for ScriptedEditor {
    fn edit(&self, _: &str) -> Result<String, matrixctl::error::Error> {
        Ok(self.0.clone())
    }
}

fn deps(vars: &'static [(&'static str, &'static str)]) -> Deps {
    Deps {
        env: Box::new(move |name| {
            vars.iter()
                .find(|(k, _)| *k == name)
                .map(|(_, v)| v.to_string())
        }),
        settings_file: Ok(None),
        run_command: Box::new(|_, _| Err("no commands in tests".into())),
        sleeper: Box::new(NoSleep),
        editor: Box::new(ScriptedEditor(String::new())),
        browse: Box::new(Vec::new),
        keep_going: Box::new(|| false),
        installer: Box::new(GithubInstaller::new(None, None)),
        ask_claude: Box::new(|_| Err("no Claude Code in tests".into())),
        job_system: None,
        this_program: Err("no program in tests".into()),
        run_program: Box::new(|_| Err("no programs in tests".into())),
    }
}

const TOKEN_ENV: &[(&str, &str)] = &[("MATRIXCTL_TOKEN", "sekret-token-0123456789")];

fn go(stub: &Stub, deps: &Deps, args: &[&str]) -> (u8, String, String) {
    let mut all = vec!["matrixctl", "--url", &stub.url];
    all.extend_from_slice(args);
    let (mut out, mut err) = (Vec::new(), Vec::new());
    let code = run(all, deps, &mut out, &mut err);
    (
        code,
        String::from_utf8(out).unwrap(),
        String::from_utf8(err).unwrap(),
    )
}

#[test]
fn status_shows_the_fields_and_the_version_in_use() {
    let stub = Stub::start(board(|_| None));
    let (code, out, _) = go(&stub, &deps(TOKEN_ENV), &["status"]);
    assert_eq!(code, 0);
    for want in [
        "api version:    1",
        "10.3.1",
        "42 s",
        "1690 kB",
        "connections:    0 open, peak 4 (outgoing)",
        "london",
        "ok",
    ] {
        assert!(out.contains(want), "{out}");
    }
    assert_eq!(stub.requests(), ["GET /versions", "GET /v1/status"]);
}

#[test]
fn status_leaves_out_the_connections_of_a_board_that_does_not_report_them() {
    let stub = Stub::start(board(|req| {
        let old = fixture!("status").replace(r#""connections": {"open": 0, "peak": 4}, "#, "");
        (req.path == "/v1/status").then_some((200, old))
    }));
    let (code, out, _) = go(&stub, &deps(TOKEN_ENV), &["status"]);
    assert_eq!(code, 0);
    assert!(
        out.contains("free memory:") && !out.contains("connections:"),
        "{out}"
    );
}

#[test]
fn status_as_json() {
    let stub = Stub::start(board(|_| None));
    let (_, out, _) = go(&stub, &deps(TOKEN_ENV), &["--json", "status"]);
    let value: serde_json::Value = serde_json::from_str(&out).unwrap();
    assert_eq!(value["config_state"], "ok");
    assert_eq!(value["api_version"], 1);
    assert_eq!(value["connections"]["peak"], 4);
}

#[test]
fn a_wrong_token_is_refused_and_never_printed() {
    let stub = Stub::start(board(|_| None));
    let (code, out, err) = go(
        &stub,
        &deps(&[("MATRIXCTL_TOKEN", "wrong-token-wrong-token")]),
        &["status"],
    );
    assert_eq!(code, 1);
    assert!(err.contains("refused the token") && !err.contains("wrong-token") && out.is_empty());
}

#[test]
fn a_missing_token_is_an_error() {
    let stub = Stub::start(board(|_| None));
    let (code, _, err) = go(&stub, &deps(&[]), &["status"]);
    assert_eq!(code, 1);
    assert!(err.contains("no token"), "{err}");
    assert!(stub.requests().is_empty());
}

#[test]
fn an_incompatible_board_stops_with_advice() {
    let stub = Stub::start(board(|req| {
        (req.path == "/versions").then(|| (200, r#"{"versions":[2,3],"latest":3}"#.into()))
    }));
    let (code, _, err) = go(&stub, &deps(TOKEN_ENV), &["status"]);
    assert_eq!(code, 1);
    assert!(
        err.contains("[2, 3]") && err.contains("upgrade matrixctl"),
        "{err}"
    );
}

#[test]
fn a_newer_board_with_the_common_version_and_extra_fields_works() {
    let stub = Stub::start(board(|req| match req.path.as_str() {
        "/versions" => Some((200, r#"{"versions":[1,2],"latest":2,"more":1}"#.into())),
        "/v1/status" => Some((200, r#"{"config_state":"ok","future":{"a":1}}"#.into())),
        _ => None,
    }));
    let (code, out, _) = go(&stub, &deps(TOKEN_ENV), &["status"]);
    assert_eq!(code, 0, "{out}");
    assert!(stub.requests().contains(&"GET /v1/status".to_string()));
}

#[test]
fn reboot_posts() {
    let stub = Stub::start(board(|_| None));
    let (code, out, _) = go(&stub, &deps(TOKEN_ENV), &["reboot"]);
    assert_eq!(code, 0);
    assert_eq!(out, "rebooting\n");
    assert_eq!(stub.requests()[1], "POST /v1/reboot");
}

#[test]
fn a_reboot_the_board_refuses_is_an_error_with_its_reason() {
    let stub = Stub::start(board(|req| {
        (req.path == "/v1/reboot").then(|| {
            (
                409,
                r#"{"error":"an installed release is waiting to confirm itself"}"#.to_string(),
            )
        })
    }));
    let (code, out, err) = go(&stub, &deps(TOKEN_ENV), &["reboot"]);
    assert_eq!(code, 1);
    assert_eq!(out, "");
    assert!(
        err.contains("an installed release is waiting to confirm itself"),
        "{err}"
    );
}

#[test]
fn reload_posts() {
    let stub = Stub::start(board(|_| None));
    let (code, out, _) = go(&stub, &deps(TOKEN_ENV), &["reload"]);
    assert_eq!(code, 0);
    assert!(out.contains("reloading"));
    assert_eq!(stub.requests()[1], "POST /v1/reload");
}

#[test]
fn status_shows_the_release_and_whether_updating_is_on() {
    let stub = Stub::start(board(|_| None));
    let (_, out, _) = go(&stub, &deps(TOKEN_ENV), &["status"]);
    assert!(out.contains("release:        v0.1.3"), "{out}");
    assert!(out.contains("updates:        idle"), "{out}");
}

#[test]
fn version_shows_the_tool_and_the_board() {
    let stub = Stub::start(board(|_| None));
    let (code, out, _) = go(&stub, &deps(TOKEN_ENV), &["version"]);
    assert_eq!(code, 0);
    assert_eq!(
        out,
        format!(
            "matrixctl  v{}\nboard      v0.1.3\n",
            env!("CARGO_PKG_VERSION")
        )
    );
}

const NOTE: &str = "note: board v999.0.0; matrixctl v";

#[test]
fn a_newer_board_adds_a_note_on_stderr_and_leaves_stdout_alone() {
    let stub = Stub::start_as(Some("v999.0.0"), board(|_| None));
    let (code, out, err) = go(&stub, &deps(TOKEN_ENV), &["status"]);
    assert_eq!(code, 0);
    assert!(out.contains("release:        v0.1.3"), "{out}");
    assert!(!out.contains("note:"), "{out}");
    assert_eq!(
        err,
        format!(
            "{NOTE}{}; run `matrixctl update cli` to update to the latest version\n",
            env!("CARGO_PKG_VERSION")
        )
    );
}

#[test]
fn the_note_is_printed_once_however_many_requests_the_command_makes() {
    let stub = Stub::start_as(Some("v999.0.0"), board_that_checks());
    let (_, _, err) = go(&stub, &deps(TOKEN_ENV), &["update", "check"]);
    assert!(stub.requests().len() > 2, "{:?}", stub.requests());
    assert_eq!(err.matches("note:").count(), 1, "{err}");
}

#[test]
fn the_note_follows_a_json_answer_without_changing_it() {
    let stub = Stub::start_as(Some("v999.0.0"), board(|_| None));
    let (_, plain, _) = go(
        &Stub::start(board(|_| None)),
        &deps(TOKEN_ENV),
        &["--json", "status"],
    );
    let (_, out, err) = go(&stub, &deps(TOKEN_ENV), &["--json", "status"]);
    assert_eq!(out, plain);
    assert!(err.starts_with(NOTE), "{err}");
}

#[test]
fn the_note_comes_after_an_error_message() {
    let stub = Stub::start_as(
        Some("v999.0.0"),
        board(|req| (req.path == "/v1/status").then(|| (500, "{}".to_string()))),
    );
    let (code, _, err) = go(&stub, &deps(TOKEN_ENV), &["status"]);
    assert_eq!(code, 1);
    let lines: Vec<&str> = err.lines().collect();
    assert!(lines.len() >= 2, "{err}");
    assert!(
        lines.last().is_some_and(|line| line.starts_with(NOTE)),
        "{err}"
    );
}

#[test]
fn no_note_when_the_board_is_not_newer_or_names_no_release() {
    let same = format!("v{}", env!("CARGO_PKG_VERSION"));
    for release in [Some(same.as_str()), Some("v0.0.1"), Some("latest"), None] {
        let stub = Stub::start_as(release, board(|_| None));
        let (code, _, err) = go(&stub, &deps(TOKEN_ENV), &["status"]);
        assert_eq!(code, 0);
        assert_eq!(err, "", "{release:?}");
    }
}

/// A board whose update status changes once it has been asked to check, as the real one does at its next step.
fn board_that_checks() -> Handler {
    let asked = Arc::new(Mutex::new(false));
    board(move |req| {
        let mut asked = asked.lock().unwrap();
        match (req.method.as_str(), req.path.as_str()) {
            ("POST", "/v1/update/check") => {
                *asked = true;
                None
            }
            ("GET", "/v1/status") if *asked => Some((
                200,
                fixture!("status").replace(
                    r#""checked": null, "result": null"#,
                    r#""checked": "2026-12-07T03:00:00", "result": "v0.2.0 available""#,
                ),
            )),
            _ => None,
        }
    })
}

#[test]
fn update_check_posts_and_prints_what_the_board_found() {
    let stub = Stub::start(board_that_checks());
    let (code, out, _) = go(&stub, &deps(TOKEN_ENV), &["update", "check"]);
    assert_eq!(code, 0);
    assert!(out.contains("update:   v0.2.0 available"), "{out}");
    assert_eq!(
        stub.requests(),
        [
            "GET /versions",
            "GET /v1/status",
            "POST /v1/update/check",
            "GET /v1/status"
        ]
    );
}

#[test]
fn an_update_the_board_refuses_is_an_error_with_its_reason() {
    let stub = Stub::start(board(|req| {
        (req.path == "/v1/update/apply").then(|| (409, fixture!("update_refused_409").to_string()))
    }));
    let (code, out, err) = go(&stub, &deps(TOKEN_ENV), &["update", "apply"]);
    assert_eq!(code, 1);
    assert_eq!(out, "");
    assert!(
        err.contains("the board will not update: updating is switched off"),
        "{err}"
    );
}

#[test]
fn log_show_sends_the_limit_and_prints_lines() {
    let stub = Stub::start(board(|_| None));
    let (code, out, _) = go(&stub, &deps(TOKEN_ENV), &["log", "show", "-n", "7"]);
    assert_eq!(code, 0);
    assert!(out.contains("wifi up"));
    assert_eq!(stub.requests()[1], "GET /v1/log?limit=7");
}

#[test]
fn log_follow_reports_a_restart_and_dropped_lines() {
    let polls = Arc::new(Mutex::new(0));
    let counter = Arc::clone(&polls);
    let stub = Stub::start(board(move |req| {
        if !req.path.starts_with("/v1/log") {
            return None;
        }
        let mut n = counter.lock().unwrap();
        *n += 1;
        let page = match *n {
            1 => {
                r#"{"boot":"a","next":2,"dropped":0,"lines":[{"seq":0,"t":0,"text":"first"},{"seq":1,"t":1,"text":"second"}]}"#
            }
            2 => r#"{"boot":"a","next":50,"dropped":9,"lines":[{"seq":49,"t":9,"text":"late"}]}"#,
            3 => r#"{"boot":"b","next":0,"dropped":0,"lines":[]}"#,
            _ => r#"{"boot":"b","next":1,"dropped":0,"lines":[{"seq":0,"t":0,"text":"rebooted"}]}"#,
        };
        Some((200, page.into()))
    }));
    let mut d = deps(TOKEN_ENV);
    let calls = Arc::new(Mutex::new(0));
    d.keep_going = Box::new(move || {
        let mut n = calls.lock().unwrap();
        *n += 1;
        *n <= 8
    });
    let (code, out, _) = go(&stub, &d, &["log", "follow", "-n", "2"]);
    assert_eq!(code, 0);
    let first = out.find("first").unwrap();
    let missed = out.find("-- 9 lines missed --").unwrap();
    let restarted = out.find("-- board restarted --").unwrap();
    let rebooted = out.find("rebooted").unwrap();
    assert!(
        first < missed && missed < restarted && restarted < rebooted,
        "{out}"
    );
    let requests = stub.requests();
    assert!(requests.contains(&"GET /v1/log?since=2".to_string()));
    assert!(requests.contains(&"GET /v1/log?since=0".to_string()));
}

#[test]
fn config_show_get_and_the_position_error() {
    let stub = Stub::start(board(|_| None));
    let d = deps(TOKEN_ENV);
    let (_, out, _) = go(&stub, &d, &["config", "show"]);
    assert!(out.contains("<hidden>") && out.contains("london"));
    let (code, out, _) = go(&stub, &d, &["config", "get", "app.london.location"]);
    assert_eq!((code, out.as_str()), (0, "London,UK\n"));
    let (code, _, err) = go(&stub, &d, &["config", "get", "app.0.location"]);
    assert_eq!(code, 1);
    assert!(err.contains("by their name"), "{err}");
}

/// A board whose boot id changes after the PUT, as a reload does.
fn rebooting_board(state: &'static str) -> Handler {
    let put_done = Arc::new(Mutex::new(false));
    board(move |req| {
        let mut done = put_done.lock().unwrap();
        match (req.method.as_str(), req.path.as_str()) {
            ("PUT", "/v1/config") => {
                *done = true;
                None
            }
            ("GET", "/v1/status") if *done => Some((
                200,
                format!(r#"{{"boot":"new","config_state":"{state}","config_error":"bad json"}}"#),
            )),
            _ => None,
        }
    })
}

#[test]
fn config_set_validates_then_puts_the_whole_file_keeping_hidden_values() {
    let stub = Stub::start(rebooting_board("ok"));
    let (code, out, err) = go(
        &stub,
        &deps(TOKEN_ENV),
        &["config", "set", "app.london.location", "Paris,FR"],
    );
    assert_eq!(code, 0, "{err}");
    assert!(out.contains("config: ok"));
    let requests = stub.requests();
    let order: Vec<&str> = requests.iter().map(String::as_str).collect();
    assert_eq!(
        order,
        [
            "GET /versions",
            "GET /v1/config",
            "POST /v1/config/validate",
            "GET /v1/status",
            "PUT /v1/config",
            "GET /v1/status"
        ]
    );
    let sent: serde_json::Value = serde_json::from_str(&stub.body_of("PUT")).unwrap();
    assert_eq!(sent["app"][0]["location"], "Paris,FR");
    assert_eq!(sent["api_keys"]["tfl"], "<hidden>");
    assert_eq!(sent["control_api"]["token"], "<hidden>");
}

#[test]
fn set_parses_json_values_and_string_forces_text() {
    let stub = Stub::start(rebooting_board("ok"));
    go(
        &stub,
        &deps(TOKEN_ENV),
        &["config", "set", "control_api.port", "5001"],
    );
    let sent: serde_json::Value = serde_json::from_str(&stub.body_of("PUT")).unwrap();
    assert_eq!(sent["control_api"]["port"], 5001);
    let stub = Stub::start(rebooting_board("ok"));
    go(
        &stub,
        &deps(TOKEN_ENV),
        &["config", "set", "--string", "hostname", "5001"],
    );
    let sent: serde_json::Value = serde_json::from_str(&stub.body_of("PUT")).unwrap();
    assert_eq!(sent["hostname"], "5001");
}

#[test]
fn a_422_lists_every_error_and_nothing_is_put() {
    let errors = r#"{"errors":[{"path":"app.london.type","message":"unknown app type"},{"path":"hostname","message":"bad"}]}"#;
    let stub = Stub::start(board(move |req| {
        (req.path == "/v1/config/validate").then(|| (422, errors.into()))
    }));
    let (code, _, err) = go(&stub, &deps(TOKEN_ENV), &["config", "set", "hostname", "x"]);
    assert_eq!(code, 1);
    assert!(
        err.contains("app.london.type: unknown app type") && err.contains("hostname: bad"),
        "{err}"
    );
    assert!(!stub.requests().iter().any(|r| r.starts_with("PUT")));
}

#[test]
fn the_validate_fixture_422_is_shown_as_path_message() {
    let stub = Stub::start(board(|req| {
        (req.path == "/v1/config/validate").then(|| (422, fixture!("validate_422").into()))
    }));
    let (_, _, err) = go(&stub, &deps(TOKEN_ENV), &["config", "set", "hostname", "x"]);
    assert!(err.contains("app.london.type: unknown app type"), "{err}");
}

#[test]
fn a_409_says_the_board_cannot_save() {
    let stub = Stub::start(board(|req| {
        (req.method == "PUT").then(|| (409, fixture!("put_409").into()))
    }));
    let (code, _, err) = go(&stub, &deps(TOKEN_ENV), &["config", "set", "hostname", "x"]);
    assert_eq!(code, 1);
    assert!(
        err.contains("cannot save") && err.contains("the flash is read-only: the drive is set up for editing from a computer (usb_edit, or the button held at power-up)"),
        "{err}"
    );
}

#[test]
fn a_fallback_after_the_save_is_a_failure_with_the_reason() {
    let stub = Stub::start(rebooting_board("fallback"));
    let (code, _, err) = go(&stub, &deps(TOKEN_ENV), &["config", "set", "hostname", "x"]);
    assert_eq!(code, 1);
    assert!(
        err.contains("fallback") && err.contains("bad json"),
        "{err}"
    );
}

#[test]
fn validate_checks_a_file_without_putting() {
    let dir = tempfile::tempdir().unwrap();
    let file = dir.path().join("c.json");
    std::fs::write(&file, fixture!("config_masked")).unwrap();
    let stub = Stub::start(board(|_| None));
    let (code, out, _) = go(
        &stub,
        &deps(TOKEN_ENV),
        &["config", "validate", file.to_str().unwrap()],
    );
    assert_eq!((code, out.as_str()), (0, "valid\n"));
    assert_eq!(
        stub.requests(),
        ["GET /versions", "POST /v1/config/validate"]
    );
}

#[test]
fn pull_writes_the_configuration_and_push_sends_it() {
    let dir = tempfile::tempdir().unwrap();
    let file = dir.path().join("c.json");
    let stub = Stub::start(rebooting_board("ok"));
    let d = deps(TOKEN_ENV);
    let (code, _, _) = go(&stub, &d, &["config", "pull", file.to_str().unwrap()]);
    assert_eq!(code, 0);
    let pulled: serde_json::Value =
        serde_json::from_str(&std::fs::read_to_string(&file).unwrap()).unwrap();
    assert_eq!(pulled["hostname"], "matrix-display");
    let (code, _, err) = go(&stub, &d, &["config", "push", file.to_str().unwrap()]);
    assert_eq!(code, 0, "{err}");
    assert_eq!(
        serde_json::from_str::<serde_json::Value>(&stub.body_of("PUT")).unwrap(),
        pulled
    );
}

#[test]
fn edit_submits_what_the_editor_returns() {
    let stub = Stub::start(rebooting_board("ok"));
    let mut d = deps(TOKEN_ENV);
    d.editor = Box::new(ScriptedEditor(r#"{"hostname":"edited"}"#.into()));
    let (code, out, err) = go(&stub, &d, &["config", "edit"]);
    assert_eq!(code, 0, "{err}");
    assert!(out.contains("config: ok"));
    assert_eq!(stub.body_of("PUT"), r#"{"hostname":"edited"}"#);
}

#[test]
fn app_list_shows_names_and_unnamed_entries_by_position() {
    let config = r#"{"app":[{"name":"a","type":"clock"},{"type":"weather"}]}"#;
    let stub = Stub::start(board(move |req| {
        (req.path == "/v1/config").then(|| (200, config.into()))
    }));
    let (code, out, _) = go(&stub, &deps(TOKEN_ENV), &["app", "list"]);
    assert_eq!(code, 0);
    assert_eq!(out, "a  clock\n[1]  weather  (no name)\n");
}

#[test]
fn app_add_remove_move_and_name_change_the_list() {
    let config =
        r#"{"app":[{"name":"a","type":"clock"},{"type":"weather"},{"name":"c","type":"clock"}]}"#;
    let put_done = Arc::new(Mutex::new(false));
    let flag = Arc::clone(&put_done);
    let make = move || {
        let flag = Arc::clone(&flag);
        board(move |req| match (req.method.as_str(), req.path.as_str()) {
            ("GET", "/v1/config") => Some((200, config.into())),
            ("PUT", _) => {
                *flag.lock().unwrap() = true;
                None
            }
            ("GET", "/v1/status") if *flag.lock().unwrap() => {
                Some((200, r#"{"boot":"new","config_state":"ok"}"#.into()))
            }
            _ => None,
        })
    };
    let sent = |args: &[&str]| {
        *put_done.lock().unwrap() = false;
        let stub = Stub::start(make());
        let (code, _, err) = go(&stub, &deps(TOKEN_ENV), args);
        assert_eq!(code, 0, "{err}");
        serde_json::from_str::<serde_json::Value>(&stub.body_of("PUT")).unwrap()
    };
    let added = sent(&[
        "app",
        "add",
        "weather",
        "--name",
        "d",
        "location=London,UK",
        "scale=2",
    ]);
    assert_eq!(
        added["app"][3],
        serde_json::json!({"type":"weather","name":"d","location":"London,UK","scale":2})
    );
    assert_eq!(
        sent(&["app", "remove", "a"])["app"]
            .as_array()
            .unwrap()
            .len(),
        2
    );
    assert_eq!(
        sent(&["app", "move", "a", "--after", "c"])["app"][2]["name"],
        "a"
    );
    assert_eq!(sent(&["app", "name", "1", "w"])["app"][1]["name"], "w");
}

#[test]
fn discover_lists_boards() {
    let stub = Stub::start(board(|_| None));
    let mut d = deps(TOKEN_ENV);
    d.browse = Box::new(|| {
        vec![Board {
            hostname: "matrix-display.local".into(),
            address: "10.0.0.5".into(),
            port: 5000,
        }]
    });
    let (code, out, _) = go(&stub, &d, &["discover"]);
    assert_eq!(code, 0);
    assert_eq!(out, "matrix-display.local  10.0.0.5  5000\n");
}

#[test]
fn without_a_url_the_only_board_found_is_used() {
    let stub = Stub::start(board(|_| None));
    let port: u16 = stub.url.rsplit(':').next().unwrap().parse().unwrap();
    let mut d = deps(TOKEN_ENV);
    d.browse = Box::new(move || {
        vec![Board {
            hostname: "h".into(),
            address: "127.0.0.1".into(),
            port,
        }]
    });
    let (mut out, mut err) = (Vec::new(), Vec::new());
    let code = run(["matrixctl", "status"], &d, &mut out, &mut err);
    let err = String::from_utf8(err).unwrap();
    assert_eq!(code, 0, "{err}");
    assert!(
        err.starts_with(&format!("using h (127.0.0.1:{port}) found by discovery")),
        "{err}"
    );
    assert!(stub.requests().len() == 2);
}

#[test]
fn several_boards_without_a_url_are_listed_and_the_url_setting_picks_one() {
    let stub = Stub::start(board(|_| None));
    let mut d = deps(TOKEN_ENV);
    d.browse = Box::new(|| {
        vec![
            Board {
                hostname: "a.local".into(),
                address: "10.0.0.1".into(),
                port: 5000,
            },
            Board {
                hostname: "b.local".into(),
                address: "10.0.0.2".into(),
                port: 5000,
            },
        ]
    });
    let (mut out, mut err) = (Vec::new(), Vec::new());
    assert_eq!(run(["matrixctl", "status"], &d, &mut out, &mut err), 1);
    assert!(String::from_utf8(err).unwrap().contains("b.local"));
    d.settings_file = Ok(Some(format!("url = \"{}\"", stub.url)));
    let (mut out, mut err) = (Vec::new(), Vec::new());
    assert_eq!(run(["matrixctl", "status"], &d, &mut out, &mut err), 0);
}

#[test]
fn usage_errors_exit_2_and_help_exits_0() {
    let d = deps(TOKEN_ENV);
    let (mut out, mut err) = (Vec::new(), Vec::new());
    assert_eq!(run(["matrixctl", "nonsense"], &d, &mut out, &mut err), 2);
    assert_eq!(run(["matrixctl", "--help"], &d, &mut out, &mut err), 0);
}

#[test]
fn an_unreadable_settings_file_is_reported() {
    let stub = Stub::start(board(|_| None));
    let mut d = deps(TOKEN_ENV);
    d.settings_file = Err("cannot read the settings file /x: permission denied".into());
    let (code, _, err) = go(&stub, &d, &["status"]);
    assert_eq!(code, 1);
    assert!(err.contains("permission denied"), "{err}");
    assert!(stub.requests().is_empty());
}

#[test]
fn a_board_without_a_versioned_api_says_so() {
    let stub = Stub::start(board(|req| {
        (req.path == "/versions").then(|| (404, String::new()))
    }));
    let (code, _, err) = go(&stub, &deps(TOKEN_ENV), &["status"]);
    assert_eq!(code, 1);
    assert!(err.contains("no versioned API"), "{err}");
}

#[test]
fn a_whitespace_only_edit_puts_nothing() {
    let stub = Stub::start(board(|_| None));
    let mut d = deps(TOKEN_ENV);
    d.editor = Box::new(ScriptedEditor(format!(
        "\n\n  {}  \n",
        fixture!("config_masked").replace('\n', " ")
    )));
    let (code, out, _) = go(&stub, &d, &["config", "edit"]);
    assert_eq!((code, out.as_str()), (0, "no changes\n"));
    assert!(!stub.requests().iter().any(|r| r.starts_with("PUT")));
}

#[test]
fn app_add_string_keeps_values_as_text_and_refuses_a_duplicate_name() {
    let stub = Stub::start(rebooting_board("ok"));
    let (code, _, err) = go(
        &stub,
        &deps(TOKEN_ENV),
        &[
            "app",
            "add",
            "weather",
            "--name",
            "p",
            "--string",
            "zip=12345",
        ],
    );
    assert_eq!(code, 0, "{err}");
    let sent: serde_json::Value = serde_json::from_str(&stub.body_of("PUT")).unwrap();
    assert_eq!(sent["app"][1]["zip"], "12345");
    let (code, _, err) = go(
        &stub,
        &deps(TOKEN_ENV),
        &["app", "add", "weather", "--name", "london"],
    );
    assert_eq!(code, 1);
    assert!(err.contains("already named"), "{err}");
}

#[test]
fn app_commands_on_a_cycle_list_say_to_rename_it() {
    let config = r#"{"cycle":[{"type":"clock"}]}"#;
    let stub = Stub::start(board(move |req| {
        (req.path == "/v1/config").then(|| (200, config.into()))
    }));
    let (code, _, err) = go(&stub, &deps(TOKEN_ENV), &["app", "list"]);
    assert_eq!(code, 1);
    assert!(err.contains("rename it to `app`"), "{err}");
}

#[test]
fn control_characters_in_log_text_are_not_printed() {
    let page = r#"{"boot":"b","next":1,"dropped":0,"lines":[{"seq":0,"t":0,"text":"hi\u001b[31m\tthere\u0007"}]}"#;
    let stub = Stub::start(board(move |req| {
        req.path.starts_with("/v1/log").then(|| (200, page.into()))
    }));
    let (_, out, _) = go(&stub, &deps(TOKEN_ENV), &["log", "show"]);
    assert!(
        out.contains("hi[31m\tthere\n") && !out.contains('\u{1b}') && !out.contains('\u{7}'),
        "{out:?}"
    );
}

#[test]
fn a_token_with_a_newline_is_refused_before_any_request() {
    let stub = Stub::start(board(|_| None));
    let mut d = deps(&[]);
    d.settings_file = Ok(Some("token = \"abc\\ndef\"".into()));
    let (code, _, err) = go(&stub, &d, &["status"]);
    assert_eq!(code, 1);
    assert!(
        err.contains("control character") && !err.contains("abc"),
        "{err}"
    );
    assert!(stub.requests().is_empty());
}

// --- claude-usage

const USAGE: &str = r#"{"is_error":false,"num_turns":0,"result":"Current session: 55% used · 4h of 5h\nCurrent week (all models): 17% used · day 2 of 7"}"#;

fn with_claude(answer: Result<&'static str, &'static str>) -> Deps {
    Deps {
        ask_claude: Box::new(move |program| {
            assert_eq!(program, "claude");
            answer.map(str::to_string).map_err(str::to_string)
        }),
        ..deps(TOKEN_ENV)
    }
}

#[test]
fn claude_usage_sends_the_percentages_and_prints_them() {
    let stub = Stub::start(board(|_| None));
    let (code, out, err) = go(&stub, &with_claude(Ok(USAGE)), &["claude-usage"]);
    assert_eq!((code, out.as_str()), (0, "5h: 55%\n7d: 17%\n"), "{err}");
    assert_eq!(stub.requests(), ["GET /versions", "PUT /v1/claude-usage"]);
    assert_eq!(stub.body_of("PUT"), r#"{"five_hour":55,"seven_day":17}"#);
}

#[test]
fn claude_usage_as_json_and_with_no_app_to_show_it() {
    let stub = Stub::start(board(|req| {
        (req.method == "PUT").then(|| (200, r#"{"shown":false}"#.into()))
    }));
    let (_, out, _) = go(&stub, &with_claude(Ok(USAGE)), &["--json", "claude-usage"]);
    let value: serde_json::Value = serde_json::from_str(&out).unwrap();
    assert_eq!(
        value,
        serde_json::json!({"five_hour": 55, "seven_day": 17, "shown": false})
    );
    let (code, out, _) = go(&stub, &with_claude(Ok(USAGE)), &["claude-usage"]);
    assert!(code == 0 && out.contains("no claude_usage app"), "{out}");
}

#[test]
fn nothing_is_sent_when_claude_code_gives_no_numbers() {
    for (answer, want) in [
        (
            Err("it did not finish within 60 seconds"),
            "did not finish within 60",
        ),
        (Ok("Not logged in"), "not JSON"),
    ] {
        let stub = Stub::start(board(|_| None));
        let (code, out, err) = go(&stub, &with_claude(answer), &["claude-usage"]);
        assert_eq!((code, out.as_str()), (1, ""));
        assert!(err.contains(want), "{err}");
        assert_eq!(stub.requests(), ["GET /versions"]);
    }
}

#[test]
fn only_claude_usage_limits_token_cmd() {
    for (command, limited) in [("claude-usage", true), ("status", false)] {
        let stub = Stub::start(board(|_| None));
        let deps = Deps {
            env: Box::new(|_| None),
            settings_file: Ok(Some("token_cmd = \"x\"".into())),
            run_command: Box::new(move |_, limit| {
                assert_eq!(limit.is_some(), limited);
                Ok("sekret-token-0123456789".into())
            }),
            ..with_claude(Ok(USAGE))
        };
        assert_eq!(go(&stub, &deps, &[command]).0, 0);
    }
}

#[test]
fn a_board_too_old_for_claude_usage_says_so() {
    let stub = Stub::start(board(|req| {
        (req.method == "PUT").then(|| (404, fixture!("not_found_404").into()))
    }));
    let (code, _, err) = go(&stub, &with_claude(Ok(USAGE)), &["claude-usage"]);
    assert!(
        code == 1 && err.contains("cannot show Claude usage"),
        "{err}"
    );
}

#[test]
fn a_board_that_does_not_answer_is_given_up_on_at_the_limit() {
    // Accepts connections and never answers them.
    let silent = TcpListener::bind("127.0.0.1:0").unwrap();
    let url = format!("http://{}", silent.local_addr().unwrap());
    let transport = UreqTransport::with_timeout(&url, "token", Duration::from_millis(300));
    let started = std::time::Instant::now();
    assert!(transport.send("GET", "/versions", None).is_err());
    let took = started.elapsed();
    assert!(
        took > Duration::from_millis(200) && took < Duration::from_secs(5),
        "{took:?}"
    );
}

#[cfg(unix)]
mod background_job {
    use super::*;
    use matrixctl::background_job::System;
    use std::path::Path;

    /// A home with a `claude` on its PATH, and dependencies that run the job commands as systemd would, all well.
    fn install_in(home: &Path, settings: &str, args: &[&str]) -> (u8, String, String) {
        let bin = home.join("my bin");
        std::fs::create_dir_all(&bin).unwrap();
        std::fs::write(bin.join("claude"), "").unwrap();
        let home = home.to_str().unwrap().to_string();
        let deps = Deps {
            env: Box::new(move |name| match name {
                "HOME" => Some(home.clone()),
                "PATH" => Some(format!("/nowhere:{home}/my bin")),
                "MATRIXCTL_TOKEN" => Some("only-in-the-shell-0123".into()),
                _ => None,
            }),
            settings_file: Ok(Some(settings.to_string())),
            job_system: Some(System::Systemd),
            this_program: Ok("/opt/matrixctl".into()),
            run_program: Box::new(|_| Ok(String::new())),
            ..deps(&[])
        };
        let (mut out, mut err) = (Vec::new(), Vec::new());
        let mut all = vec!["matrixctl"];
        all.extend_from_slice(args);
        let code = run(all, &deps, &mut out, &mut err);
        (
            code,
            String::from_utf8(out).unwrap(),
            String::from_utf8(err).unwrap(),
        )
    }

    #[test]
    fn install_records_full_paths_and_the_url_but_no_token_and_remove_undoes_it() {
        let home = tempfile::tempdir().unwrap();
        let install = ["--url", "http://board:5000", "claude-usage", "install"];
        let (code, out, err) = install_in(home.path(), "token = \"in-the-file-012345\"", &install);
        assert!(code == 0 && out.starts_with("installed"), "{err}");
        let unit = home
            .path()
            .join(".config/systemd/user/matrixctl-claude-usage.service");
        let text = std::fs::read_to_string(&unit).unwrap();
        let command = format!(
            "ExecStart=:\"/opt/matrixctl\" \"--url\" \"http://board:5000\" \"claude-usage\" \"--claude\" \"{}/my bin/claude\"",
            home.path().display()
        );
        assert!(text.contains(&command), "{text}");
        assert!(!text.contains("012345") && !text.contains("only-in-the-shell"));

        let remove = ["claude-usage", "remove"];
        assert_eq!(install_in(home.path(), "", &remove).1, "removed\n");
        assert!(!unit.exists());
        let (code, out, _) = install_in(home.path(), "", &remove);
        assert_eq!((code, out.as_str()), (0, "there was no background job\n"));
    }

    #[test]
    fn install_needs_a_saved_token_and_a_claude_that_is_there() {
        let home = tempfile::tempdir().unwrap();
        let (code, _, err) = install_in(home.path(), "", &["claude-usage", "install"]);
        assert!(code == 1 && err.contains("settings file"), "{err}");
        let missing = ["claude-usage", "install", "--claude", "/no/such/claude"];
        let (code, _, err) = install_in(home.path(), "token_cmd = \"x\"", &missing);
        assert!(code == 1 && err.contains("--claude <path>"), "{err}");
        assert!(!home.path().join(".config").exists());
    }

    #[test]
    fn install_is_refused_where_there_is_nothing_to_run_it() {
        let stub = Stub::start(board(|_| None));
        let (code, _, err) = go(&stub, &deps(TOKEN_ENV), &["claude-usage", "install"]);
        assert!(code == 1 && err.contains("macOS and Linux only"), "{err}");
    }
}
