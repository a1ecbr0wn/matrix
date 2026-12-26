//! A configuration being edited.

use std::sync::Mutex;

use matrix_core::cancel::lock;
use matrix_core::error::AppError;
use matrix_core::{apps, path};
use serde_json::Value;

use crate::error::BoardError;
use crate::types::AppEntry;

/// A copy of the board's configuration to change and then save, kept with the copy as it was loaded. Values cross as
/// JSON text. A change that fails leaves the draft as it was.
#[derive(uniffi::Object)]
pub struct ConfigDraft {
    loaded: Value,
    config: Mutex<Value>,
}

impl ConfigDraft {
    /// A draft of `loaded`, the configuration as the board gave it.
    pub(crate) fn new(loaded: Value) -> Self {
        ConfigDraft {
            config: Mutex::new(loaded.clone()),
            loaded,
        }
    }

    /// The configuration as it was loaded.
    pub(crate) fn loaded(&self) -> &Value {
        &self.loaded
    }

    /// A copy of the configuration with the changes so far.
    pub(crate) fn config(&self) -> Value {
        lock(&self.config).clone()
    }
}

#[uniffi::export]
impl ConfigDraft {
    /// The value at `path`, as JSON text. A path is dotted, with a list member chosen by its name, as in
    /// `app.london.location`; a segment that holds a dot is quoted. A secret that is set reads as `"<hidden>"`.
    pub fn get(&self, path: &str) -> Result<String, BoardError> {
        let segments = path::parse(path)?;
        Ok(path::get(&lock(&self.config), &segments)?.to_string())
    }

    /// Put the value in the JSON text `json` at `path`. The last key of the path may be new. A secret left as
    /// `"<hidden>"` keeps the value the board has.
    pub fn set(&self, path: &str, json: &str) -> Result<(), BoardError> {
        let segments = path::parse(path)?;
        let value = serde_json::from_str(json)?;
        Ok(path::set(&mut lock(&self.config), &segments, value)?)
    }

    /// The entries of the `app` list in order.
    pub fn apps(&self) -> Result<Vec<AppEntry>, BoardError> {
        let entries = apps::list(&lock(&self.config))?;
        Ok(entries.into_iter().map(AppEntry::from).collect())
    }

    /// Add an app of type `kind` called `name` at the end of the list. `options` is a JSON object with its other
    /// settings, which may not include `type` or `name`.
    pub fn add_app(&self, kind: &str, name: &str, options: &str) -> Result<(), BoardError> {
        let Value::Object(fields) = serde_json::from_str(options)? else {
            return Err(BoardError::Apps {
                problem: AppError::EntryNotAnObject.into(),
            });
        };
        let fields = fields.into_iter().collect();
        Ok(apps::add(&mut lock(&self.config), kind, name, fields)?)
    }

    /// Put the app in the JSON object `json` in place of the one at `position`, from 0. It has a name only if `json`
    /// gives it one.
    pub fn replace_app(&self, position: u32, json: &str) -> Result<(), BoardError> {
        let entry = serde_json::from_str(json)?;
        let mut config = lock(&self.config);
        Ok(apps::replace_at(&mut config, position as usize, entry)?)
    }

    /// Give the app at `position`, from 0, the name `name`.
    pub fn name_app(&self, position: u32, name: &str) -> Result<(), BoardError> {
        let mut config = lock(&self.config);
        Ok(apps::set_name(&mut config, position as usize, name)?)
    }

    /// Remove the app at `position`, from 0.
    pub fn remove_app(&self, position: u32) -> Result<(), BoardError> {
        Ok(apps::remove_at(&mut lock(&self.config), position as usize)?)
    }

    /// Move the app at `from` so that it ends up at position `to`, both from 0.
    pub fn move_app(&self, from: u32, to: u32) -> Result<(), BoardError> {
        let mut config = lock(&self.config);
        Ok(apps::move_to(&mut config, from as usize, to as usize)?)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::error::{AppProblem, PathProblem};
    use serde_json::json;

    /// A draft with a named app, an unnamed one and a setting this library does not know.
    fn draft() -> ConfigDraft {
        ConfigDraft::new(json!({
            "display": {"brightness": 0.5, "new_setting": [1, 2]},
            "app": [{"name": "london", "type": "weather"}, {"type": "date"}],
        }))
    }

    /// The names and types of the apps in `draft`.
    fn apps(draft: &ConfigDraft) -> Vec<(u32, Option<String>, String)> {
        let entries = draft.apps().unwrap();
        entries
            .into_iter()
            .map(|e| (e.position, e.name, e.kind))
            .collect()
    }

    #[test]
    fn values_cross_as_json_and_the_loaded_copy_is_kept() {
        let draft = draft();
        assert_eq!(draft.get("display.new_setting").unwrap(), "[1,2]");
        draft.set("display.brightness", "0.25").unwrap();
        assert_eq!(draft.get("display.brightness").unwrap(), "0.25");
        assert_eq!(draft.config()["display"]["brightness"], json!(0.25));
        assert_eq!(draft.loaded()["display"]["brightness"], json!(0.5));
        assert_eq!(draft.config()["display"]["new_setting"], json!([1, 2]));
    }

    #[test]
    fn text_that_is_not_json_is_refused_without_repeating_it() {
        let draft = draft();
        let error = draft.set("display.brightness", "sekret").unwrap_err();
        assert_eq!(error, BoardError::NotJson { line: 1, column: 1 });
        assert!(!error.to_string().contains("sekret"));
        assert_eq!(draft.config(), *draft.loaded());
    }

    #[test]
    fn a_path_that_leads_nowhere_says_where() {
        assert_eq!(
            draft().get("display.nope"),
            Err(BoardError::Path {
                problem: PathProblem::NoKey {
                    key: "nope".into(),
                    at: "display".into()
                }
            })
        );
    }

    #[test]
    fn apps_are_changed_by_position() {
        let draft = draft();
        let name = |name: &str| Some(name.to_string());
        draft.add_app("bus", "94", r#"{"stop_id": "490"}"#).unwrap();
        draft.move_app(2, 0).unwrap();
        draft.name_app(2, "today").unwrap();
        assert_eq!(
            apps(&draft),
            [
                (0, name("94"), "bus".into()),
                (1, name("london"), "weather".into()),
                (2, name("today"), "date".into())
            ]
        );
        assert_eq!(draft.get("app.94").unwrap_err(), {
            let problem = PathProblem::Position {
                position: "94".into(),
                at: "app".into(),
            };
            BoardError::Path { problem }
        });
        draft.replace_app(1, r#"{"type": "football"}"#).unwrap();
        draft.remove_app(0).unwrap();
        assert_eq!(
            apps(&draft),
            [
                (0, None, "football".into()),
                (1, name("today"), "date".into())
            ]
        );
    }

    #[test]
    fn a_change_to_the_apps_that_cannot_be_made_says_why() {
        let draft = draft();
        let problem = |result: Result<(), BoardError>| match result {
            Err(BoardError::Apps { problem }) => problem,
            other => panic!("{other:?}"),
        };
        assert_eq!(
            problem(draft.remove_app(2)),
            AppProblem::NoPosition {
                position: 2,
                count: 2
            }
        );
        assert_eq!(
            problem(draft.add_app("bus", "94", "[]")),
            AppProblem::EntryNotAnObject
        );
        assert_eq!(
            problem(draft.add_app("bus", "94", r#"{"type": "x"}"#)),
            AppProblem::ReservedField {
                field: "type".into()
            }
        );
        assert_eq!(draft.config(), *draft.loaded());
    }
}
