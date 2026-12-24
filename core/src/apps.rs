//! Operations on the `app` list of a configuration, addressed by entry name.

use serde::Serialize;
use serde_json::{Map, Value};

use crate::error::{AppError, Error};

/// One entry of the list: where it is, from 0, its name if it has one, and its type.
#[derive(Debug, PartialEq, Serialize)]
pub struct Entry {
    pub position: usize,
    pub name: Option<String>,
    #[serde(rename = "type")]
    pub kind: String,
}

/// An error when the configuration still calls the list `cycle`.
fn check_list(config: &Value) -> Result<(), Error> {
    if config.get("app").is_none() && config.get("cycle").is_some() {
        return Err(AppError::StillCycle.into());
    }
    Ok(())
}

/// The entries of the `app` list; none when there is no list.
fn entries(config: &Value) -> Result<&[Value], Error> {
    check_list(config)?;
    match config.get("app").and_then(Value::as_array) {
        Some(items) => Ok(items),
        None => Ok(&[]),
    }
}

/// The `app` list, to change; an error when there is none.
fn entries_mut(config: &mut Value) -> Result<&mut Vec<Value>, Error> {
    check_list(config)?;
    config
        .as_object_mut()
        .and_then(|map| map.get_mut("app"))
        .and_then(Value::as_array_mut)
        .ok_or(AppError::NoList.into())
}

/// The name of `entry`, if it has one.
fn name_of(entry: &Value) -> Option<&str> {
    entry.get("name").and_then(Value::as_str)
}

/// The position of the entry called `name`.
fn find(items: &[Value], name: &str) -> Result<usize, Error> {
    items
        .iter()
        .position(|e| name_of(e) == Some(name))
        .ok_or_else(|| AppError::NotFound(name.to_string()).into())
}

/// An error when one of `items` is called `name`.
fn refuse_duplicate(items: &[Value], name: &str) -> Result<(), Error> {
    if items.iter().any(|e| name_of(e) == Some(name)) {
        return Err(AppError::Duplicate(name.to_string()).into());
    }
    Ok(())
}

/// The entries of the `app` list in order, each with its position, name and type (`?` when it has no type).
pub fn list(config: &Value) -> Result<Vec<Entry>, Error> {
    Ok(entries(config)?
        .iter()
        .enumerate()
        .map(|(position, e)| Entry {
            position,
            name: name_of(e).map(str::to_string),
            kind: match e.get("type").and_then(Value::as_str) {
                Some(kind) => kind.to_string(),
                None => "?".to_string(),
            },
        })
        .collect())
}

/// Append an entry of `kind` called `name` with the extra `fields`, which may not include `type` or `name`, making
/// the list if there is none. An error when another entry has the name.
pub fn add(
    config: &mut Value,
    kind: &str,
    name: &str,
    fields: Vec<(String, Value)>,
) -> Result<(), Error> {
    check_list(config)?;
    if let Some((key, _)) = fields.iter().find(|(k, _)| k == "type" || k == "name") {
        return Err(AppError::ReservedField(key.clone()).into());
    }
    refuse_duplicate(entries(config)?, name)?;
    let mut entry = Map::new();
    entry.insert("type".into(), kind.into());
    entry.insert("name".into(), name.into());
    entry.extend(fields);
    let map = config.as_object_mut().ok_or(AppError::NotAnObject)?;
    let list = map.entry("app").or_insert_with(|| Value::Array(Vec::new()));
    list.as_array_mut()
        .ok_or(AppError::NotAList)?
        .push(Value::Object(entry));
    Ok(())
}

/// Remove the entry called `name`; an error when no entry has that name.
pub fn remove(config: &mut Value, name: &str) -> Result<(), Error> {
    let items = entries_mut(config)?;
    let index = find(items, name)?;
    items.remove(index);
    Ok(())
}

/// Move the entry `name` to just after the entry `after`.
pub fn move_after(config: &mut Value, name: &str, after: &str) -> Result<(), Error> {
    if name == after {
        return Err(AppError::AfterItself.into());
    }
    let items = entries_mut(config)?;
    find(items, after)?;
    let moved = items.remove(find(items, name)?);
    let target = find(items, after)?;
    items.insert(target + 1, moved);
    Ok(())
}

/// Give the entry at `position` (from 0, as `list` gives it) the name `name`. An error when there is no app at `position`
/// or another app already has `name`.
pub fn set_name(config: &mut Value, position: usize, name: &str) -> Result<(), Error> {
    let items = entries_mut(config)?;
    let count = items.len();
    if !items.get(position).is_some_and(|e| e.is_object()) {
        return Err(AppError::NoPosition { position, count }.into());
    }
    for (index, other) in items.iter().enumerate() {
        if index != position && name_of(other) == Some(name) {
            return Err(AppError::Duplicate(name.to_string()).into());
        }
    }
    if let Some(map) = items[position].as_object_mut() {
        map.insert("name".into(), name.into());
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn config() -> Value {
        json!({"app": [
            {"name": "a", "type": "clock"},
            {"type": "weather"},
            {"name": "c", "type": "tube_station", "label": "SOU"}
        ]})
    }

    fn names(c: &Value) -> Vec<Option<&str>> {
        entries(c)
            .unwrap()
            .iter()
            .map(|e| e["name"].as_str())
            .collect()
    }

    #[test]
    fn lists_with_positions_and_unnamed_entries() {
        let l = list(&config()).unwrap();
        assert_eq!(l.len(), 3);
        assert_eq!(
            l[1],
            Entry {
                position: 1,
                name: None,
                kind: "weather".into()
            }
        );
        assert_eq!(l[2].name.as_deref(), Some("c"));
    }

    #[test]
    fn adds_to_the_end_with_parsed_fields() {
        let mut c = config();
        add(
            &mut c,
            "weather",
            "d",
            vec![
                ("location".into(), json!("London,UK")),
                ("n".into(), json!(3)),
            ],
        )
        .unwrap();
        assert_eq!(
            c["app"][3],
            json!({"type": "weather", "name": "d", "location": "London,UK", "n": 3})
        );
        let mut empty = json!({});
        add(&mut empty, "clock", "x", vec![]).unwrap();
        assert_eq!(empty["app"].as_array().unwrap().len(), 1);
        assert_eq!(
            add(&mut c, "clock", "e", vec![("name".into(), json!("z"))]),
            Err(AppError::ReservedField("name".into()).into())
        );
    }

    #[test]
    fn removes_by_name() {
        let mut c = config();
        remove(&mut c, "a").unwrap();
        assert_eq!(names(&c), [None, Some("c")]);
        assert_eq!(
            remove(&mut c, "nobody"),
            Err(AppError::NotFound("nobody".into()).into())
        );
    }

    #[test]
    fn moves_after_another_entry() {
        let mut c = config();
        move_after(&mut c, "a", "c").unwrap();
        assert_eq!(names(&c), [None, Some("c"), Some("a")]);
        move_after(&mut c, "a", "c").unwrap();
        assert_eq!(names(&c), [None, Some("c"), Some("a")]);
        assert!(move_after(&mut c, "a", "a").is_err());
        assert!(move_after(&mut c, "a", "nobody").is_err());
        assert!(move_after(&mut c, "nobody", "a").is_err());
    }

    #[test]
    fn names_an_entry_by_position() {
        let mut c = config();
        set_name(&mut c, 1, "w").unwrap();
        assert_eq!(c["app"][1]["name"], json!("w"));
        assert_eq!(
            set_name(&mut c, 9, "x"),
            Err(AppError::NoPosition {
                position: 9,
                count: 3
            }
            .into())
        );
    }

    #[test]
    fn refuses_duplicate_names() {
        let mut c = config();
        assert_eq!(
            add(&mut c, "clock", "a", vec![]),
            Err(AppError::Duplicate("a".into()).into())
        );
        assert!(set_name(&mut c, 1, "c").is_err());
        assert!(set_name(&mut c, 0, "a").is_ok());
    }

    #[test]
    fn a_cycle_list_is_an_error_for_every_app_command() {
        let mut c = json!({"cycle": [{"type": "clock"}]});
        let looks_like = |e: Error| e == Error::Apps(AppError::StillCycle);
        assert!(looks_like(list(&c).unwrap_err()));
        assert!(looks_like(add(&mut c, "clock", "x", vec![]).unwrap_err()));
        assert!(looks_like(remove(&mut c, "x").unwrap_err()));
        assert!(looks_like(move_after(&mut c, "x", "y").unwrap_err()));
        assert!(looks_like(set_name(&mut c, 0, "x").unwrap_err()));
    }
}
