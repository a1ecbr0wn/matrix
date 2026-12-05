//! The tool's settings: `~/.config/matrixctl/config.toml`, overridden by `MATRIXCTL_URL` and `MATRIXCTL_TOKEN`.

use serde::Deserialize;

use crate::client::Error;

/// The settings from the settings file, where the board is and how to get its token. `Debug` never shows the token.
#[derive(Default, Deserialize, PartialEq)]
pub struct Settings {
    pub url: Option<String>,
    pub token: Option<String>,
    pub token_cmd: Option<String>,
}

impl std::fmt::Debug for Settings {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("Settings")
            .field("url", &self.url)
            .field("token", &self.token.as_ref().map(|_| "<hidden>"))
            .field("token_cmd", &self.token_cmd)
            .finish()
    }
}

/// A token is text with no control characters; a stray newline or escape would corrupt the header.
fn checked(token: &str) -> Result<String, Error> {
    if token.chars().any(char::is_control) {
        return Err(Error::User(
            "the token contains a control character (a stray newline or escape?); check the token setting, MATRIXCTL_TOKEN or token_cmd".into(),
        ));
    }
    Ok(token.to_string())
}

/// The user's home directory, ignoring a blank value: `HOME` and then `USERPROFILE` on Unix, the other way round on
/// Windows, where a `HOME` set by Git Bash or MSYS is a path such as `/c/Users/x` that a native program cannot use.
/// `windows` says which; it is a parameter so that both orders can be tested on any host. `env` looks up a variable
/// by name. Returns `None` when neither variable holds a non-blank value.
pub fn home_dir(windows: bool, env: &dyn Fn(&str) -> Option<String>) -> Option<String> {
    let names = if windows {
        ["USERPROFILE", "HOME"]
    } else {
        ["HOME", "USERPROFILE"]
    };
    names
        .into_iter()
        .filter_map(env)
        .find(|value| !value.trim().is_empty())
}

/// Where the settings file lives, as `<home>/.config/matrixctl/config.toml`, given the home directory.
pub fn file_path(home: &str) -> String {
    format!("{home}/.config/matrixctl/config.toml")
}

impl Settings {
    /// The settings file's text (if there is one) with `MATRIXCTL_URL` and `MATRIXCTL_TOKEN` on top. An error when the
    /// text is not valid TOML.
    pub fn load(file: Option<&str>, env: &dyn Fn(&str) -> Option<String>) -> Result<Self, Error> {
        let mut settings: Settings = match file {
            Some(text) => toml::from_str(text).map_err(|e| {
                Error::User(format!("the settings file is not valid: {}", e.message()))
            })?,
            None => Settings::default(),
        };
        let given = |name| {
            env(name)
                .map(|v| v.trim().to_string())
                .filter(|v| !v.is_empty())
        };
        settings.token = settings.token.map(|t| t.trim().to_string());
        if let Some(url) = given("MATRIXCTL_URL") {
            settings.url = Some(url);
        }
        if let Some(token) = given("MATRIXCTL_TOKEN") {
            settings.token = Some(token);
        }
        Ok(settings)
    }

    /// The token: the setting, else the trimmed output of `token_cmd`.
    pub fn token(&self, run: &dyn Fn(&str) -> Result<String, String>) -> Result<String, Error> {
        if let Some(token) = self.token.as_ref().filter(|t| !t.is_empty()) {
            return checked(token);
        }
        if let Some(command) = &self.token_cmd {
            let output = run(command).map_err(|e| Error::User(format!("token_cmd failed: {e}")))?;
            let token = output.trim();
            if token.is_empty() {
                return Err(Error::User("token_cmd printed nothing".into()));
            }
            return checked(token);
        }
        Err(Error::User(
            "no token: set MATRIXCTL_TOKEN, or `token` or `token_cmd` in the settings file".into(),
        ))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn env<'a>(pairs: &'a [(&'a str, &'a str)]) -> impl Fn(&str) -> Option<String> + 'a {
        move |name| {
            pairs
                .iter()
                .find(|(k, _)| *k == name)
                .map(|(_, v)| v.to_string())
        }
    }

    #[test]
    fn the_home_directory_is_home_then_userprofile_on_unix_and_the_reverse_on_windows() {
        let both = env(&[("HOME", "/c/Users/a"), ("USERPROFILE", "C:\\Users\\a")]);
        assert_eq!(home_dir(false, &both), Some("/c/Users/a".to_string()));
        assert_eq!(home_dir(true, &both), Some("C:\\Users\\a".to_string()));
        let only_home = env(&[("HOME", "/home/a")]);
        assert_eq!(home_dir(true, &only_home), Some("/home/a".to_string()));
        let blank_home = env(&[("HOME", " "), ("USERPROFILE", "C:\\u")]);
        assert_eq!(home_dir(false, &blank_home), Some("C:\\u".to_string()));
        assert_eq!(home_dir(false, &env(&[])), None);
    }

    #[test]
    fn reads_the_file() {
        let s = Settings::load(Some("url = \"http://a:5000\"\ntoken = \"t\""), &env(&[])).unwrap();
        assert_eq!(s.url.as_deref(), Some("http://a:5000"));
        assert_eq!(s.token.as_deref(), Some("t"));
    }

    #[test]
    fn the_environment_overrides_the_file() {
        let file = "url = \"http://a\"\ntoken = \"t\"";
        let vars = [("MATRIXCTL_URL", "http://b"), ("MATRIXCTL_TOKEN", "u")];
        let s = Settings::load(Some(file), &env(&vars)).unwrap();
        assert_eq!(s.url.as_deref(), Some("http://b"));
        assert_eq!(s.token.as_deref(), Some("u"));
    }

    #[test]
    fn a_bad_file_is_an_error_and_a_missing_one_is_fine() {
        assert!(Settings::load(Some("url = "), &env(&[])).is_err());
        assert_eq!(
            Settings::load(None, &env(&[])).unwrap(),
            Settings::default()
        );
    }

    #[test]
    fn the_token_comes_from_the_command_trimmed() {
        let s = Settings::load(Some("token_cmd = \"pass show matrix\""), &env(&[])).unwrap();
        let token = s.token(&|cmd| {
            assert_eq!(cmd, "pass show matrix");
            Ok("  secret\n".into())
        });
        assert_eq!(token.unwrap(), "secret");
    }

    #[test]
    fn tokens_are_trimmed_and_control_characters_refused() {
        let vars = [("MATRIXCTL_TOKEN", " abc \n")];
        let s = Settings::load(Some("token = \" file-token \\n\""), &env(&vars)).unwrap();
        assert_eq!(s.token(&|_| Err("no".into())).unwrap(), "abc");
        let s = Settings::load(Some("token = \" file-token \\n\""), &env(&[])).unwrap();
        assert_eq!(s.token(&|_| Err("no".into())).unwrap(), "file-token");
        let s = Settings {
            token: Some("ab\ncd".into()),
            ..Settings::default()
        };
        let message = s.token(&|_| Err("no".into())).unwrap_err().to_string();
        assert!(
            message.contains("control character") && !message.contains("ab"),
            "{message}"
        );
        let s = Settings {
            token_cmd: Some("x".into()),
            ..Settings::default()
        };
        assert!(s.token(&|_| Ok("a\u{1b}b".into())).is_err());
    }

    #[test]
    fn debug_never_shows_the_token() {
        let s = Settings {
            token: Some("supersecret-token".into()),
            ..Settings::default()
        };
        let text = format!("{s:?}");
        assert!(
            text.contains("<hidden>") && !text.contains("supersecret"),
            "{text}"
        );
    }

    #[test]
    fn the_token_setting_beats_the_command() {
        let s = Settings::load(Some("token = \"a\"\ntoken_cmd = \"x\""), &env(&[])).unwrap();
        assert_eq!(s.token(&|_| Err("no".into())).unwrap(), "a");
    }

    #[test]
    fn no_token_is_an_error_that_does_not_echo_anything_secret() {
        let s = Settings::default();
        assert!(s.token(&|_| Ok(String::new())).is_err());
        let s = Settings {
            token_cmd: Some("x".into()),
            ..Settings::default()
        };
        assert!(s.token(&|_| Ok("\n".into())).is_err());
        assert!(s.token(&|_| Err("exit 1".into())).is_err());
    }
}
