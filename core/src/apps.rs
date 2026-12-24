//! Operations on the `app` list of a configuration, addressed by entry name or by position.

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

/// An error when `items` has no entry at `position`.
fn check_position(items: &[Value], position: usize) -> Result<(), Error> {
    let count = items.len();
    if position < count {
        Ok(())
    } else {
        Err(AppError::NoPosition { position, count }.into())
    }
}

/// An error when one of `items` other than the one at `position` is called `name`.
fn refuse_duplicate_beside(items: &[Value], position: usize, name: &str) -> Result<(), Error> {
    for (index, other) in items.iter().enumerate() {
        if index != position && name_of(other) == Some(name) {
            return Err(AppError::Duplicate(name.to_string()).into());
        }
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
    refuse_duplicate_beside(items, position, name)?;
    if let Some(map) = items[position].as_object_mut() {
        map.insert("name".into(), name.into());
    }
    Ok(())
}

/// Put `entry` in place of the one at `position` (from 0). An error when there is no app at `position`, `entry` is not an
/// object, or another app has its name. An `entry` with no name leaves the app unnamed. The
/// board judges its other fields.
pub fn replace_at(config: &mut Value, position: usize, entry: Value) -> Result<(), Error> {
    let items = entries_mut(config)?;
    check_position(items, position)?;
    if !entry.is_object() {
        return Err(AppError::EntryNotAnObject.into());
    }
    if let Some(name) = name_of(&entry) {
        refuse_duplicate_beside(items, position, name)?;
    }
    items[position] = entry;
    Ok(())
}

/// Remove the entry at `position` (from 0); an error when there is none.
pub fn remove_at(config: &mut Value, position: usize) -> Result<(), Error> {
    let items = entries_mut(config)?;
    check_position(items, position)?;
    items.remove(position);
    Ok(())
}

/// Move the entry at `from` so that it ends up at position `to` (both from 0). An error when there is no app at either.
pub fn move_to(config: &mut Value, from: usize, to: usize) -> Result<(), Error> {
    let items = entries_mut(config)?;
    check_position(items, from)?;
    check_position(items, to)?;
    let moved = items.remove(from);
    items.insert(to, moved);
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

    /// The error for `position` in a list of three.
    fn no_position(position: usize) -> Result<(), Error> {
        Err(AppError::NoPosition { position, count: 3 }.into())
    }

    #[test]
    fn replaces_an_entry_by_position() {
        let mut c = config();
        let bus = json!({"type": "bus_stop"});
        replace_at(&mut c, 0, bus.clone()).unwrap();
        assert_eq!(c["app"][0], bus);
        // It may keep its own name, but not take another's.
        let renamed = json!({"type": "clock", "name": "c"});
        replace_at(&mut c, 2, renamed.clone()).unwrap();
        let before = c.clone();
        assert_eq!(
            replace_at(&mut c, 1, renamed),
            Err(AppError::Duplicate("c".into()).into())
        );
        assert_eq!(
            replace_at(&mut c, 1, json!("clock")),
            Err(AppError::EntryNotAnObject.into())
        );
        assert_eq!(replace_at(&mut c, 3, bus), no_position(3));
        assert_eq!(c, before);
    }

    #[test]
    fn removes_an_entry_by_position() {
        let mut c = config();
        remove_at(&mut c, 1).unwrap();
        assert_eq!(names(&c), [Some("a"), Some("c")]);
        assert_eq!(remove_at(&mut config(), 3), no_position(3));
    }

    #[test]
    fn moves_an_entry_to_a_position() {
        let moved = |from, to| {
            let mut c = config();
            move_to(&mut c, from, to).unwrap();
            c["app"]
                .as_array()
                .unwrap()
                .iter()
                .map(|e| e["type"].as_str().unwrap().to_string())
                .collect::<Vec<_>>()
        };
        assert_eq!(moved(1, 0), ["weather", "clock", "tube_station"]);
        assert_eq!(moved(0, 2), ["weather", "tube_station", "clock"]);
        assert_eq!(moved(2, 0), ["tube_station", "clock", "weather"]);
        assert_eq!(moved(1, 1), ["clock", "weather", "tube_station"]);
        let mut c = config();
        assert_eq!(move_to(&mut c, 3, 0), no_position(3));
        assert_eq!(move_to(&mut c, 0, 3), no_position(3));
        assert_eq!(c, config());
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
        assert!(looks_like(replace_at(&mut c, 0, json!({})).unwrap_err()));
        assert!(looks_like(remove_at(&mut c, 0).unwrap_err()));
        assert!(looks_like(move_to(&mut c, 0, 0).unwrap_err()));
    }
}
