//! Addressing a value in the configuration by dotted path, with array members selected by `name`.

use serde_json::Value;

use crate::client::Error;

fn user(message: String) -> Error {
    Error::User(message)
}

/// Split a path into segments. A segment containing a dot or a space is quoted: `app."a.b".label`.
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
                    None => return Err(user(format!("unterminated quote in path `{path}`"))),
                }
            }
            if !matches!(chars.peek(), None | Some('.')) {
                return Err(user(format!(
                    "expected `.` after a quoted segment in `{path}`"
                )));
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
            return Err(user(format!("empty segment in path `{path}`")));
        }
        segments.push(segment);
        if chars.next().is_none() {
            return Ok(segments);
        }
    }
}

fn name_of(member: &Value) -> Option<&str> {
    member.get("name").and_then(Value::as_str)
}

/// The position of the member of `items` that has the name `segment`.
fn find_member(items: &[Value], segment: &str, walked: &str) -> Result<usize, Error> {
    let at = if walked.is_empty() {
        "the top level"
    } else {
        walked
    };
    if !items.iter().any(|m| name_of(m).is_some()) {
        return Err(user(format!(
            "the members of `{at}` have no name, so they cannot be addressed; use `matrixctl config edit`"
        )));
    }
    if !segment.is_empty() && segment.chars().all(|c| c.is_ascii_digit()) {
        return Err(user(format!(
            "`{segment}` is a position; address the members of `{at}` by their name instead"
        )));
    }
    items
        .iter()
        .position(|m| name_of(m) == Some(segment))
        .ok_or_else(|| user(format!("`{at}` has no entry named `{segment}`")))
}

fn step<'a>(value: &'a Value, segment: &str, walked: &str) -> Result<&'a Value, Error> {
    match value {
        Value::Object(map) => map
            .get(segment)
            .ok_or_else(|| user(format!("no key `{segment}` at `{walked}`"))),
        Value::Array(items) => Ok(&items[find_member(items, segment, walked)?]),
        _ => Err(user(format!(
            "`{walked}` is a single value, it has no `{segment}`"
        ))),
    }
}

fn step_mut<'a>(value: &'a mut Value, segment: &str, walked: &str) -> Result<&'a mut Value, Error> {
    match value {
        Value::Object(map) => map
            .get_mut(segment)
            .ok_or_else(|| user(format!("no key `{segment}` at `{walked}`"))),
        Value::Array(items) => {
            let index = find_member(items, segment, walked)?;
            Ok(&mut items[index])
        }
        _ => Err(user(format!(
            "`{walked}` is a single value, it has no `{segment}`"
        ))),
    }
}

/// The value at `segments`.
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

/// Replace the value at `segments`; the last key of an object may be new.
pub fn set(root: &mut Value, segments: &[String], new: Value) -> Result<(), Error> {
    let Some((last, parents)) = segments.split_last() else {
        return Err(user("empty path".into()));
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

/// Parse a command-line value: JSON when it is valid JSON (and `as_string` is off), else a string.
pub fn parse_value(text: &str, as_string: bool) -> Value {
    if as_string {
        return Value::String(text.to_string());
    }
    match serde_json::from_str(text) {
        Ok(value) => value,
        Err(_) => Value::String(text.to_string()),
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
        let message = get(&config(), &p("app.2.label")).unwrap_err().to_string();
        assert!(message.contains("by their name"), "{message}");
    }

    #[test]
    fn unnamed_members_cannot_be_addressed() {
        let message = get(&config(), &p("plain.clock")).unwrap_err().to_string();
        assert!(message.contains("config edit"), "{message}");
        let message = get(&config(), &p("plain.0")).unwrap_err().to_string();
        assert!(message.contains("config edit"), "{message}");
    }

    #[test]
    fn missing_names_and_keys_are_errors() {
        assert!(get(&config(), &p("app.nobody.label")).is_err());
        assert!(get(&config(), &p("display.nothing")).is_err());
        assert!(get(&config(), &p("display.brightness.x")).is_err());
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

    #[test]
    fn values_are_json_when_valid_else_strings() {
        assert_eq!(parse_value("12", false), json!(12));
        assert_eq!(parse_value("true", false), json!(true));
        assert_eq!(parse_value("{\"a\":1}", false), json!({"a": 1}));
        assert_eq!(parse_value("hello", false), json!("hello"));
        assert_eq!(parse_value("12", true), json!("12"));
    }
}
