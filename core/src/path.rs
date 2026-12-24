//! Addressing a value in the configuration by dotted path, with array members selected by `name`.

use serde_json::Value;

use crate::error::{Error, PathError};

/// Split a path into segments at its dots. A segment that contains a dot is quoted: `app."a.b".label`. An unclosed
/// quote, text straight after a closing quote, or an empty segment is an error.
pub fn parse(path: &str) -> Result<Vec<String>, Error> {
    let mut segments = Vec::new();
    let mut chars = path.chars().peekable();
    loop {
        let mut segment = String::new();
        if chars.peek() == Some(&'"') {
            chars.next();
            loop {
                match chars.next() {
                    Some('"') => break,
                    Some(c) => segment.push(c),
                    None => return Err(PathError::UnterminatedQuote { path: path.into() }.into()),
                }
            }
            if !matches!(chars.peek(), None | Some('.')) {
                return Err(PathError::ExpectedDot { path: path.into() }.into());
            }
        } else {
            while let Some(&c) = chars.peek() {
                if c == '.' {
                    break;
                }
                segment.push(c);
                chars.next();
            }
        }
        if segment.is_empty() {
            return Err(PathError::EmptySegment { path: path.into() }.into());
        }
        segments.push(segment);
        if chars.next().is_none() {
            return Ok(segments);
        }
    }
}

/// The name of a list `member`, if it has one.
fn name_of(member: &Value) -> Option<&str> {
    member.get("name").and_then(Value::as_str)
}

/// The position of the member of `items`, the list at `walked`, that has the name `segment`.
fn find_member(items: &[Value], segment: &str, walked: &str) -> Result<usize, Error> {
    let at = walked.to_string();
    if !items.iter().any(|m| name_of(m).is_some()) {
        return Err(PathError::Unnamed { at }.into());
    }
    if !segment.is_empty() && segment.chars().all(|c| c.is_ascii_digit()) {
        let position = segment.to_string();
        return Err(PathError::Position { position, at }.into());
    }
    items
        .iter()
        .position(|m| name_of(m) == Some(segment))
        .ok_or_else(|| {
            let name = segment.to_string();
            PathError::NoEntry { name, at }.into()
        })
}

/// The error for an object at `walked` that has no key `segment`.
fn no_key(segment: &str, walked: &str) -> Error {
    PathError::NoKey {
        key: segment.to_string(),
        at: walked.to_string(),
    }
    .into()
}

/// The error for looking for `segment` inside a value at `walked` that holds nothing else.
fn single_value(segment: &str, walked: &str) -> Error {
    PathError::SingleValue {
        key: segment.to_string(),
        at: walked.to_string(),
    }
    .into()
}

/// What `segment` leads to from `value`, which is at `walked`.
fn step<'a>(value: &'a Value, segment: &str, walked: &str) -> Result<&'a Value, Error> {
    match value {
        Value::Object(map) => map.get(segment).ok_or_else(|| no_key(segment, walked)),
        Value::Array(items) => Ok(&items[find_member(items, segment, walked)?]),
        _ => Err(single_value(segment, walked)),
    }
}

/// `step`, to change what it leads to.
fn step_mut<'a>(value: &'a mut Value, segment: &str, walked: &str) -> Result<&'a mut Value, Error> {
    match value {
        Value::Object(map) => map.get_mut(segment).ok_or_else(|| no_key(segment, walked)),
        Value::Array(items) => {
            let index = find_member(items, segment, walked)?;
            Ok(&mut items[index])
        }
        _ => Err(single_value(segment, walked)),
    }
}

/// The value at `segments`, or a `PathError` that says where the path stops leading anywhere.
pub fn get<'a>(root: &'a Value, segments: &[String]) -> Result<&'a Value, Error> {
    let mut current = root;
    let mut walked = String::new();
    for segment in segments {
        current = step(current, segment, &walked)?;
        if !walked.is_empty() {
            walked.push('.');
        }
        walked.push_str(segment);
    }
    Ok(current)
}

/// Replace the value at `segments` with `new`; the last key of an object may be new. A path that leads nowhere is a
/// `PathError`, and changes nothing.
pub fn set(root: &mut Value, segments: &[String], new: Value) -> Result<(), Error> {
    let Some((last, parents)) = segments.split_last() else {
        return Err(PathError::Empty.into());
    };
    let mut current = root;
    let mut walked = String::new();
    for segment in parents {
        current = step_mut(current, segment, &walked)?;
        if !walked.is_empty() {
            walked.push('.');
        }
        walked.push_str(segment);
    }
    match current {
        Value::Object(map) => {
            map.insert(last.clone(), new);
            Ok(())
        }
        other => {
            *step_mut(other, last, &walked)? = new;
            Ok(())
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn p(s: &str) -> Vec<String> {
        parse(s).unwrap()
    }

    fn config() -> Value {
        json!({
            "display": {"brightness": 0.5},
            "app": [
                {"name": "southfields", "type": "tube_station", "label": "SOU"},
                {"name": "london", "type": "weather"}
            ],
            "plain": [{"type": "clock"}],
            "files": {"a.b": {"c d": 1}}
        })
    }

    #[test]
    fn parses_dotted_and_quoted_segments() {
        assert_eq!(p("display.brightness"), ["display", "brightness"]);
        assert_eq!(p("files.\"a.b\".\"c d\""), ["files", "a.b", "c d"]);
        assert!(parse("").is_err() && parse("a..b").is_err() && parse("a.\"b").is_err());
        assert!(parse("a.\"b\"c").is_err());
    }

    #[test]
    fn gets_by_key_and_by_member_name() {
        let c = config();
        assert_eq!(get(&c, &p("display.brightness")).unwrap(), &json!(0.5));
        assert_eq!(get(&c, &p("app.southfields.label")).unwrap(), &json!("SOU"));
        assert_eq!(get(&c, &p("files.\"a.b\".\"c d\"")).unwrap(), &json!(1));
    }

    #[test]
    fn a_position_is_an_error_that_says_to_use_the_name() {
        let error = PathError::Position {
            position: "2".into(),
            at: "app".into(),
        };
        assert_eq!(get(&config(), &p("app.2.label")), Err(error.into()));
    }

    #[test]
    fn unnamed_members_cannot_be_addressed() {
        for path in ["plain.clock", "plain.0"] {
            let error = PathError::Unnamed { at: "plain".into() };
            assert_eq!(get(&config(), &p(path)), Err(error.into()));
        }
    }

    #[test]
    fn missing_names_and_keys_are_errors() {
        let no_entry = PathError::NoEntry {
            name: "nobody".into(),
            at: "app".into(),
        };
        assert_eq!(get(&config(), &p("app.nobody.label")), Err(no_entry.into()));
        let no_key = PathError::NoKey {
            key: "nothing".into(),
            at: "display".into(),
        };
        assert_eq!(get(&config(), &p("display.nothing")), Err(no_key.into()));
        let single = PathError::SingleValue {
            key: "x".into(),
            at: "display.brightness".into(),
        };
        assert_eq!(
            get(&config(), &p("display.brightness.x")),
            Err(single.into())
        );
    }

    #[test]
    fn sets_existing_and_new_keys() {
        let mut c = config();
        set(&mut c, &p("app.london.location"), json!("London,UK")).unwrap();
        set(&mut c, &p("display.brightness"), json!(0.8)).unwrap();
        assert_eq!(c["app"][1]["location"], json!("London,UK"));
        assert_eq!(c["display"]["brightness"], json!(0.8));
        set(
            &mut c,
            &p("app.london"),
            json!({"name": "london", "type": "clock"}),
        )
        .unwrap();
        assert_eq!(c["app"][1]["type"], json!("clock"));
        assert!(set(&mut c, &p("app.5.label"), json!(1)).is_err());
        assert!(set(&mut c, &p("nothing.deeper"), json!(1)).is_err());
    }
}
