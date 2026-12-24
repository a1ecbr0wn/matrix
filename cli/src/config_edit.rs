//! `config edit`: changing the configuration in an editor.

use matrix_core::client::Api;
use matrix_core::save::{Applied, Sleeper, submit};
use serde_json::Value;

use crate::error::Error;

/// Lets the owner change text in an editor.
pub trait Editor {
    /// Let the owner change `text`, and return the text as they left it.
    fn edit(&self, text: &str) -> Result<String, Error>;
}

/// Edits text in `$VISUAL`, else `$EDITOR`, else an editor the `edit` crate finds for the platform, on a temporary
/// `.json` file.
pub struct EnvEditor;

impl Editor for EnvEditor {
    /// Open `text` in the user's editor and return what it holds afterwards. The editor is `$VISUAL`, else `$EDITOR`
    /// (arguments allowed, as in `code -w`), else one the `edit` crate finds for the platform, such as `notepad` on
    /// Windows; no shell is involved.
    fn edit(&self, text: &str) -> Result<String, Error> {
        let mut builder = tempfile::Builder::new();
        builder.suffix(".json");
        edit::edit_with_builder(text, &builder)
            .map_err(|e| Error::User(format!("editing failed: {e}")))
    }
}

/// The configuration as text for editing and pulling.
pub fn to_text(config: &Value) -> Result<String, Error> {
    let mut text = serde_json::to_string_pretty(config)
        .map_err(|e| Error::User(format!("cannot format the configuration: {e}")))?;
    text.push('\n');
    Ok(text)
}

/// Open the configuration in the editor and submit it if it changed (whitespace alone is not a change).
pub fn edit(
    api: &Api,
    sleeper: &dyn Sleeper,
    editor: &dyn Editor,
) -> Result<Option<Applied>, Error> {
    let current = api.config()?;
    let edited = editor.edit(&to_text(&current)?)?;
    let config: Value = serde_json::from_str(&edited)
        .map_err(|e| Error::User(format!("the edited configuration is not valid JSON: {e}")))?;
    if config == current {
        return Ok(None);
    }
    Ok(Some(submit(api, sleeper, &config)?))
}

#[cfg(test)]
mod tests {
    use super::*;
    use matrix_core::testing::{CountingSleeper, Fake, reply};

    const VERSIONS: &str = r#"{"versions":[1]}"#;
    const CONFIG: &str = r#"{"display":{"brightness":0.5}}"#;

    struct FakeEditor(String);
    impl Editor for FakeEditor {
        fn edit(&self, _: &str) -> Result<String, Error> {
            Ok(self.0.clone())
        }
    }

    #[test]
    fn an_unchanged_or_whitespace_only_edit_does_nothing_and_bad_json_is_refused() {
        let text = to_text(&serde_json::from_str(CONFIG).unwrap()).unwrap();
        let fake = Fake::new(vec![
            reply(200, VERSIONS),
            reply(200, CONFIG),
            reply(200, CONFIG),
            reply(200, CONFIG),
        ]);
        let api = Api::connect(fake.clone()).unwrap();
        let sleeper = CountingSleeper::default();
        assert_eq!(edit(&api, &sleeper, &FakeEditor(text)).unwrap(), None);
        let spaced = "  {\"display\":   {\"brightness\": 0.5}}\n\n".to_string();
        assert_eq!(edit(&api, &sleeper, &FakeEditor(spaced)).unwrap(), None);
        let error = edit(&api, &sleeper, &FakeEditor("{".into())).unwrap_err();
        assert!(matches!(error, Error::User(_)));
        assert_eq!(fake.requests().len(), 4);
    }
}
