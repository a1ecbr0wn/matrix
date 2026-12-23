//! The control API client: a `Transport` that moves bytes, and `Api` that speaks the versioned endpoints.

use std::cell::RefCell;
use std::fmt;
use std::time::Duration;

use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::release_notice::RELEASE_HEADER;
use crate::versions::{SUPPORTED, negotiate};

/// One problem the board found in a configuration.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize)]
pub struct ApiError {
    pub path: String,
    pub message: String,
}

/// A failed call to the board, or a mistake in the command. `Display` gives the message shown to the user.
#[derive(Debug)]
pub enum Error {
    /// The board could not be reached.
    Network(String),
    /// The board refused the token.
    Unauthorized,
    /// Any other unexpected answer.
    Http { status: u16, message: String },
    /// The configuration was rejected (422).
    Invalid(Vec<ApiError>),
    /// The board cannot save now (409). The string is the board's own reason, such as a read-only flash.
    ReadOnly(String),
    /// The board will not update, and says why (409): updating is off, the flash is a computer's, or a release is
    /// waiting to confirm itself.
    UpdateRefused(String),
    /// No API version in common.
    Incompatible(String),
    /// The board's answer could not be read.
    BadResponse(String),
    /// The board came back running its fallback configuration.
    Fallback(Option<String>),
    /// The board did not answer again in time; the last error seen while waiting, if any.
    Timeout(Option<String>),
    /// Saved, but the board gave no boot id before the save, so a reload cannot be told from no reload.
    Unconfirmed,
    /// Saved, but the board then refused this tool's token.
    SavedTokenRejected,
    /// A mistake in the command, the settings or a file.
    User(String),
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Error::Network(e) => write!(f, "cannot reach the board: {e}"),
            Error::Unauthorized => write!(f, "the board refused the token"),
            Error::Http { status, message } => write!(f, "the board answered {status}: {message}"),
            Error::Invalid(errors) => {
                let lines: Vec<String> = errors
                    .iter()
                    .map(|e| format!("{}: {}", e.path, e.message))
                    .collect();
                write!(
                    f,
                    "the configuration was rejected, nothing was changed:\n{}",
                    lines.join("\n")
                )
            }
            Error::ReadOnly(why) => {
                write!(f, "the board cannot save now, nothing was changed: {why}")
            }
            Error::UpdateRefused(why) => write!(f, "the board will not update: {why}"),
            Error::Incompatible(m) | Error::BadResponse(m) | Error::User(m) => write!(f, "{m}"),
            Error::Fallback(why) => write!(
                f,
                "the board is running its fallback configuration: {}",
                match why {
                    Some(why) => why.as_str(),
                    None => "no reason given",
                }
            ),
            Error::Timeout(last) => {
                write!(f, "the board did not answer again within 30 seconds")?;
                match last {
                    Some(last) => write!(f, " (last error: {last})"),
                    None => write!(f, " (it kept answering from the same boot)"),
                }
            }
            Error::Unconfirmed => write!(
                f,
                "the configuration was saved, but the reload could not be confirmed: the board did not report a boot id before the save"
            ),
            Error::SavedTokenRejected => write!(
                f,
                "the configuration was saved, but the board no longer accepts this token (did you change control_api.token?)"
            ),
        }
    }
}

impl std::error::Error for Error {}

/// One answer from the board: its HTTP status and its body text.
#[derive(Debug, Clone, PartialEq)]
pub struct Reply {
    pub status: u16,
    pub body: String,
}

/// Moves one request to the board. `path` includes the version prefix.
pub trait Transport {
    fn send(&self, method: &str, path: &str, body: Option<&str>) -> Result<Reply, Error>;

    /// Like `send`, but the whole request must finish within `timeout`.
    fn send_within(
        &self,
        method: &str,
        path: &str,
        body: Option<&str>,
        _timeout: Duration,
    ) -> Result<Reply, Error> {
        self.send(method, path, body)
    }
}

/// The real transport: blocking HTTP with the bearer token.
pub struct UreqTransport {
    agent: ureq::Agent,
    base: String,
    token: String,
    release: RefCell<Option<String>>,
}

impl UreqTransport {
    /// A transport to the board at `base`, sending `token` as the bearer token. A trailing `/` on `base` is dropped.
    pub fn new(base: &str, token: &str) -> Self {
        Self::with_timeout(base, token, Duration::from_secs(10))
    }

    /// Like `new`, but each request must finish within `timeout`, not the usual 10 seconds.
    pub fn with_timeout(base: &str, token: &str, timeout: Duration) -> Self {
        let agent: ureq::Agent = ureq::Agent::config_builder()
            .http_status_as_error(false)
            .timeout_global(Some(timeout))
            .build()
            .into();
        UreqTransport {
            agent,
            base: base.trim_end_matches('/').to_string(),
            token: token.to_string(),
            release: RefCell::new(None),
        }
    }

    /// The release the board named in its latest answer that named one, or `None` if no answer has named one. An answer
    /// without the `X-Matrix-Release` header leaves the earlier value in place.
    pub fn release(&self) -> Option<String> {
        self.release.borrow().clone()
    }
}

impl UreqTransport {
    /// Sends one request to `base` + `path` with the bearer token and returns its status and body. A release named in
    /// the answer's `X-Matrix-Release` header is stored for `release`. A method other than GET, POST or PUT gives
    /// `User`, and a failure to connect or read gives `Network`.
    fn request(
        &self,
        method: &str,
        path: &str,
        body: Option<&str>,
        timeout: Option<Duration>,
    ) -> Result<Reply, Error> {
        let url = format!("{}{}", self.base, path);
        let auth = format!("Bearer {}", self.token);
        let result = match method {
            "GET" => {
                let mut builder = self.agent.get(&url).header("Authorization", &auth);
                if timeout.is_some() {
                    builder = builder.config().timeout_global(timeout).build();
                }
                builder.call()
            }
            "POST" | "PUT" => {
                let builder = if method == "POST" {
                    self.agent.post(&url)
                } else {
                    self.agent.put(&url)
                };
                let mut builder = builder
                    .header("Authorization", &auth)
                    .content_type("application/json");
                if timeout.is_some() {
                    builder = builder.config().timeout_global(timeout).build();
                }
                match body {
                    Some(text) => builder.send(text),
                    None => builder.send_empty(),
                }
            }
            other => return Err(Error::User(format!("unsupported method {other}"))),
        };
        let mut response = result.map_err(|e| Error::Network(e.to_string()))?;
        let status = response.status().as_u16();
        if let Some(tag) = response
            .headers()
            .get(RELEASE_HEADER)
            .and_then(|value| value.to_str().ok())
        {
            *self.release.borrow_mut() = Some(tag.to_string());
        }
        let body = response
            .body_mut()
            .read_to_string()
            .map_err(|e| Error::Network(e.to_string()))?;
        Ok(Reply { status, body })
    }
}

impl Transport for UreqTransport {
    fn send(&self, method: &str, path: &str, body: Option<&str>) -> Result<Reply, Error> {
        self.request(method, path, body, None)
    }

    fn send_within(
        &self,
        method: &str,
        path: &str,
        body: Option<&str>,
        timeout: Duration,
    ) -> Result<Reply, Error> {
        self.request(method, path, body, Some(timeout))
    }
}

/// The board's `GET /status` answer. Every field is optional, so a missing one reads as `None`.
#[derive(Debug, Clone, Default, Deserialize, Serialize, PartialEq)]
#[serde(default)]
pub struct Status {
    pub api_version: Option<u32>,
    pub circuitpython: Option<String>,
    pub uptime_s: Option<u64>,
    pub free_kb: Option<u64>,
    pub connections: Option<Connections>,
    pub current_app: Option<String>,
    pub config_state: Option<String>,
    pub config_error: Option<String>,
    pub update: Option<UpdateStatus>,
    pub boot: Option<String>,
}

/// The board's outgoing connections: how many are open now, and the most there were at once since it started.
#[derive(Debug, Clone, Default, Deserialize, Serialize, PartialEq)]
#[serde(default)]
pub struct Connections {
    pub open: Option<u64>,
    pub peak: Option<u64>,
}

/// What the board says about updating itself, inside its status: `state` is `idle`, `disabled`, `usb` or
/// `pending`; `version` the release it runs; `latest` the newest it has seen; `checked` when it last looked (ISO
/// text); `result` what that came to, in words; `ok` whether that went well. Every field is optional.
#[derive(Debug, Clone, Default, Deserialize, Serialize, PartialEq)]
#[serde(default)]
pub struct UpdateStatus {
    pub state: Option<String>,
    pub version: Option<String>,
    pub latest: Option<String>,
    pub checked: Option<String>,
    pub result: Option<String>,
    /// Whether the last attempt was a success: `false` for a failure or a rejected release, `None` before any.
    pub ok: Option<bool>,
}

/// What to ask a board's updater to do.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum UpdateAction {
    /// Look for a newer release, and install nothing.
    Check,
    /// Install the latest release now, whatever the time of day.
    Apply,
}

impl UpdateAction {
    /// The word the control API uses for the action, as in `POST /update/check`.
    pub fn name(self) -> &'static str {
        match self {
            UpdateAction::Check => "check",
            UpdateAction::Apply => "apply",
        }
    }
}

/// One line of the board's log: its sequence number, its time in seconds since boot and its text.
#[derive(Debug, Clone, Default, Deserialize, Serialize, PartialEq)]
#[serde(default)]
pub struct LogLine {
    pub seq: u64,
    pub t: u64,
    pub text: String,
}

/// A page of the board's log: the boot it belongs to, the sequence number to ask from next, the number of lines
/// dropped before the first line given, and the lines.
#[derive(Debug, Clone, Default, Deserialize, Serialize, PartialEq)]
#[serde(default)]
pub struct LogPage {
    pub boot: String,
    pub next: u64,
    pub dropped: u64,
    pub lines: Vec<LogLine>,
}

#[derive(Deserialize)]
struct Versions {
    versions: Vec<u32>,
}

#[derive(Deserialize)]
struct Errors {
    errors: Vec<ApiError>,
}

/// Make a board's text safe to print: no control characters, at most 200 characters.
pub fn sanitize(text: &str) -> String {
    let clean: String = text.chars().filter(|c| !c.is_control()).collect();
    clean.trim().chars().take(200).collect()
}

/// The message in an `{"error": ...}` body, with the served versions when the board lists them; any other
/// body is shown cleaned and cut. An empty body gives "no details".
fn error_text(body: &str) -> String {
    let text = match serde_json::from_str::<Value>(body) {
        Ok(value) => {
            let mut text = match value["error"].as_str() {
                Some(message) => sanitize(message),
                None => String::new(),
            };
            if let Some(versions) = value.get("versions") {
                text.push_str(&sanitize(&format!(
                    " (the board serves versions {versions})"
                )));
            }
            text
        }
        Err(_) => sanitize(body),
    };
    if text.trim().is_empty() {
        "no details given".to_string()
    } else {
        text.trim().to_string()
    }
}

fn http_error(reply: &Reply) -> Error {
    Error::Http {
        status: reply.status,
        message: error_text(&reply.body),
    }
}

fn decode<T: for<'de> Deserialize<'de>>(reply: &Reply) -> Result<T, Error> {
    serde_json::from_str(&reply.body)
        .map_err(|_| Error::BadResponse("the board's answer was not what was expected".into()))
}

/// Apart from 401, which is `Unauthorized`, success is for the caller to judge.
fn check_token(reply: Reply) -> Result<Reply, Error> {
    if reply.status == 401 {
        Err(Error::Unauthorized)
    } else {
        Ok(reply)
    }
}

/// A connection to one board's API, at the version both sides speak.
pub struct Api<'a> {
    transport: &'a dyn Transport,
    pub version: u32,
}

impl<'a> Api<'a> {
    /// Ask the board which versions it serves and use the highest one both sides speak.
    pub fn connect(transport: &'a dyn Transport) -> Result<Self, Error> {
        let reply = check_token(transport.send("GET", "/versions", None)?)?;
        if reply.status == 404 {
            return Err(Error::Incompatible(
                "this board has no versioned API; upgrade the board's software".into(),
            ));
        }
        if !(200..300).contains(&reply.status) {
            return Err(http_error(&reply));
        }
        let board: Versions = decode(&reply)?;
        let version = negotiate(&board.versions, SUPPORTED)?;
        Ok(Api { transport, version })
    }

    fn call(&self, method: &str, path: &str, body: Option<&Value>) -> Result<Reply, Error> {
        self.call_within(method, path, body, None)
    }

    fn call_within(
        &self,
        method: &str,
        path: &str,
        body: Option<&Value>,
        timeout: Option<Duration>,
    ) -> Result<Reply, Error> {
        let text = body.map(Value::to_string);
        let full = format!("/v{}{}", self.version, path);
        let reply = match timeout {
            Some(limit) => self
                .transport
                .send_within(method, &full, text.as_deref(), limit)?,
            None => self.transport.send(method, &full, text.as_deref())?,
        };
        check_token(reply)
    }

    fn ok(&self, method: &str, path: &str, body: Option<&Value>) -> Result<Reply, Error> {
        let reply = self.call(method, path, body)?;
        if (200..300).contains(&reply.status) {
            Ok(reply)
        } else {
            Err(http_error(&reply))
        }
    }

    /// `GET /status`: the board's state.
    pub fn status(&self) -> Result<Status, Error> {
        decode(&self.ok("GET", "/status", None)?)
    }

    /// `status`, but the request must finish within `timeout`.
    pub fn status_within(&self, timeout: Duration) -> Result<Status, Error> {
        let reply = self.call_within("GET", "/status", None, Some(timeout))?;
        if !(200..300).contains(&reply.status) {
            return Err(http_error(&reply));
        }
        decode(&reply)
    }

    /// `GET /config`: the running configuration, with its secrets masked.
    pub fn config(&self) -> Result<Value, Error> {
        decode(&self.ok("GET", "/config", None)?)
    }

    /// The problems the board finds in `config`; empty when it is valid. Nothing is written.
    pub fn validate(&self, config: &Value) -> Result<Vec<ApiError>, Error> {
        let reply = self.call("POST", "/config/validate", Some(config))?;
        match reply.status {
            200 => Ok(Vec::new()),
            422 => Ok(decode::<Errors>(&reply)?.errors),
            _ => Err(http_error(&reply)),
        }
    }

    /// `PUT /config`: replace the configuration; the board reloads once it has answered. A 422 gives `Invalid` and a
    /// 409 gives `ReadOnly`.
    pub fn put(&self, config: &Value) -> Result<(), Error> {
        let reply = self.call("PUT", "/config", Some(config))?;
        match reply.status {
            200 => Ok(()),
            422 => Err(Error::Invalid(decode::<Errors>(&reply)?.errors)),
            409 => Err(Error::ReadOnly(error_text(&reply.body))),
            _ => Err(http_error(&reply)),
        }
    }

    /// `POST /reboot`: ask the board to reboot, a full reset that runs `boot.py` again, unlike a reload.
    pub fn reboot(&self) -> Result<(), Error> {
        self.ok("POST", "/reboot", None).map(|_| ())
    }

    /// `POST /reload`: ask the board to reload.
    pub fn reload(&self) -> Result<(), Error> {
        self.ok("POST", "/reload", None).map(|_| ())
    }

    /// `POST /update/check` or `POST /update/apply`: ask the board's updater to act at its next step. A 409 gives
    /// `UpdateRefused` with the board's reason.
    pub fn update(&self, action: UpdateAction) -> Result<(), Error> {
        let reply = self.call("POST", &format!("/update/{}", action.name()), None)?;
        match reply.status {
            202 => Ok(()),
            409 => Err(Error::UpdateRefused(error_text(&reply.body))),
            _ => Err(http_error(&reply)),
        }
    }

    /// `PUT /claude-usage`: the percentages for the board's Claude usage app. Returns whether an app shows them.
    pub fn claude_usage(&self, usage: &Value) -> Result<bool, Error> {
        let reply = self.call("PUT", "/claude-usage", Some(usage))?;
        match reply.status {
            200 => Ok(decode::<Value>(&reply)?["shown"].as_bool().unwrap_or(false)),
            404 => Err(Error::Incompatible(
                "this board's software cannot show Claude usage; upgrade it".into(),
            )),
            _ => Err(http_error(&reply)),
        }
    }

    /// `GET /log`: the lines after `since` and at most `limit`; both are optional.
    pub fn log(&self, since: Option<u64>, limit: Option<u64>) -> Result<LogPage, Error> {
        let mut query = Vec::new();
        if let Some(since) = since {
            query.push(format!("since={since}"));
        }
        if let Some(limit) = limit {
            query.push(format!("limit={limit}"));
        }
        let path = if query.is_empty() {
            "/log".to_string()
        } else {
            format!("/log?{}", query.join("&"))
        };
        decode(&self.ok("GET", &path, None)?)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testing::{Fake, reply};
    use serde_json::json;

    #[test]
    fn connect_uses_the_highest_common_version_and_ignores_unknown_fields() {
        let fake = Fake::new(vec![reply(
            200,
            r#"{"versions":[1,2],"latest":2,"extra":true}"#,
        )]);
        assert_eq!(Api::connect(&fake).unwrap().version, 1);
        assert_eq!(fake.requests(), ["GET /versions"]);
    }

    #[test]
    fn connect_stops_when_nothing_is_in_common() {
        let fake = Fake::new(vec![reply(200, r#"{"versions":[2],"latest":2}"#)]);
        let message = Api::connect(&fake).err().unwrap().to_string();
        assert!(message.contains("upgrade matrixctl"), "{message}");
    }

    #[test]
    fn a_404_on_versions_means_no_versioned_api() {
        let fake = Fake::new(vec![reply(404, "")]);
        let message = Api::connect(&fake).err().unwrap().to_string();
        assert!(
            message.contains("no versioned API") && message.contains("upgrade the board"),
            "{message}"
        );
    }

    #[test]
    fn odd_error_bodies_give_clean_messages() {
        assert_eq!(error_text(""), "no details given");
        assert_eq!(
            error_text("<html>\x1b[31m oops\n</html>"),
            "<html>[31m oops</html>"
        );
        assert_eq!(error_text(&"x".repeat(500)).len(), 200);
        assert_eq!(error_text(r#"{"error":"bad\u0007"}"#), "bad");
        assert_eq!(error_text("{}"), "no details given");
    }

    #[test]
    fn a_401_is_unauthorized() {
        let fake = Fake::new(vec![reply(401, "")]);
        assert!(matches!(Api::connect(&fake), Err(Error::Unauthorized)));
    }

    #[test]
    fn requests_carry_the_version_prefix_and_status_ignores_unknown_fields() {
        let fake = Fake::new(vec![
            reply(200, r#"{"versions":[1]}"#),
            reply(200, r#"{"uptime_s":3,"config_state":"ok","new_thing":[1]}"#),
        ]);
        let api = Api::connect(&fake).unwrap();
        assert_eq!(api.status().unwrap().uptime_s, Some(3));
        assert_eq!(fake.requests()[1], "GET /v1/status");
    }

    #[test]
    fn a_reboot_is_a_post_to_reboot() {
        let fake = Fake::new(vec![
            reply(200, r#"{"versions":[1]}"#),
            reply(202, r#"{"rebooting":true}"#),
        ]);
        Api::connect(&fake).unwrap().reboot().unwrap();
        assert_eq!(fake.requests(), ["GET /versions", "POST /v1/reboot"]);
    }

    #[test]
    fn an_update_request_is_a_post_that_the_board_accepts_with_202() {
        let fake = Fake::new(vec![
            reply(200, r#"{"versions":[1]}"#),
            reply(202, r#"{"requested":"check"}"#),
            reply(202, r#"{"requested":"apply"}"#),
        ]);
        let api = Api::connect(&fake).unwrap();
        api.update(UpdateAction::Check).unwrap();
        api.update(UpdateAction::Apply).unwrap();
        assert_eq!(
            fake.requests(),
            [
                "GET /versions",
                "POST /v1/update/check",
                "POST /v1/update/apply"
            ]
        );
    }

    #[test]
    fn a_refused_update_carries_the_boards_reason() {
        let fake = Fake::new(vec![
            reply(200, r#"{"versions":[1]}"#),
            reply(409, r#"{"error":"updating is switched off"}"#),
            reply(500, r#"{"error":"the request failed"}"#),
        ]);
        let api = Api::connect(&fake).unwrap();
        assert!(
            matches!(api.update(UpdateAction::Apply), Err(Error::UpdateRefused(m)) if m == "updating is switched off")
        );
        assert!(matches!(
            api.update(UpdateAction::Check),
            Err(Error::Http { status: 500, .. })
        ));
    }

    #[test]
    fn a_refused_update_is_reported_in_words() {
        assert_eq!(
            Error::UpdateRefused("updating is switched off".into()).to_string(),
            "the board will not update: updating is switched off"
        );
    }

    #[test]
    fn the_update_part_of_status_is_read_and_may_be_missing() {
        let fake = Fake::new(vec![
            reply(200, r#"{"versions":[1]}"#),
            reply(
                200,
                r#"{"update":{"state":"idle","version":"v0.1.3","latest":null,"checked":null,"result":"up to date at v0.1.3"}}"#,
            ),
            reply(200, r#"{"uptime_s":3}"#),
        ]);
        let api = Api::connect(&fake).unwrap();
        assert_eq!(
            api.status().unwrap().update,
            Some(UpdateStatus {
                state: Some("idle".into()),
                version: Some("v0.1.3".into()),
                latest: None,
                checked: None,
                result: Some("up to date at v0.1.3".into()),
                ok: None,
            })
        );
        assert_eq!(api.status().unwrap().update, None);
    }

    #[test]
    fn validate_and_put_report_422_409_and_success() {
        let fake = Fake::new(vec![
            reply(200, r#"{"versions":[1]}"#),
            reply(422, r#"{"errors":[{"path":"a","message":"bad"}]}"#),
            reply(200, r#"{"valid":true}"#),
            reply(409, r#"{"error":"read-only"}"#),
            reply(422, r#"{"errors":[{"path":"b","message":"worse"}]}"#),
            reply(200, r#"{"applied":true}"#),
        ]);
        let api = Api::connect(&fake).unwrap();
        let cfg = json!({});
        assert_eq!(
            api.validate(&cfg).unwrap(),
            [ApiError {
                path: "a".into(),
                message: "bad".into()
            }]
        );
        assert!(api.validate(&cfg).unwrap().is_empty());
        assert!(matches!(api.put(&cfg), Err(Error::ReadOnly(m)) if m == "read-only"));
        assert!(matches!(api.put(&cfg), Err(Error::Invalid(e)) if e[0].path == "b"));
        assert!(api.put(&cfg).is_ok());
    }
}
