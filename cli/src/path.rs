//! Reading a value given on the command line.

use serde_json::Value;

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

    #[test]
    fn values_are_json_when_valid_else_strings() {
        assert_eq!(parse_value("12", false), json!(12));
        assert_eq!(parse_value("true", false), json!(true));
        assert_eq!(parse_value("{\"a\":1}", false), json!({"a": 1}));
        assert_eq!(parse_value("hello", false), json!("hello"));
        assert_eq!(parse_value("12", true), json!("12"));
    }
}
