//! What the tool prints: text for people, JSON for scripts.

use std::io::{self, Write};

use matrix_core::apps::Entry;
use matrix_core::client::{LogPage, Status};
use serde::Serialize;
use serde_json::{Value, json};

use crate::discover::Board;
use crate::error::Error;

/// `value` as JSON data, with a failure reported rather than hidden as null.
fn to_value<T: Serialize + ?Sized>(value: &T) -> io::Result<Value> {
    serde_json::to_value(value).map_err(io::Error::other)
}

/// Text from the board made safe to print: control characters other than tab are dropped.
pub fn printable(text: &str) -> String {
    text.chars()
        .filter(|c| !c.is_control() || *c == '\t')
        .collect()
}

/// Write `value` as one line of JSON.
pub fn json_line(out: &mut dyn Write, value: &Value) -> io::Result<()> {
    writeln!(out, "{value}")
}

/// Write `value` as indented JSON.
pub fn pretty(out: &mut dyn Write, value: &Value) -> io::Result<()> {
    let text = serde_json::to_string_pretty(value).map_err(io::Error::other)?;
    writeln!(out, "{text}")
}

/// Write the board's status as labelled text, with the connections, release and update state when the board reports
/// them, or as JSON with `api_version` added.
pub fn status(out: &mut dyn Write, status: &Status, version: u32, json: bool) -> io::Result<()> {
    if json {
        let mut value = to_value(status)?;
        value["api_version"] = version.into();
        return json_line(out, &value);
    }
    let text = |v: &Option<String>| match v {
        Some(text) => printable(text),
        None => "unknown".to_string(),
    };
    let number = |v: Option<u64>, unit: &str| match v {
        Some(n) => format!("{n}{unit}"),
        None => "unknown".to_string(),
    };
    writeln!(out, "api version:    {version}")?;
    writeln!(out, "circuitpython:  {}", text(&status.circuitpython))?;
    writeln!(out, "uptime:         {}", number(status.uptime_s, " s"))?;
    writeln!(out, "free memory:    {}", number(status.free_kb, " kB"))?;
    if let Some(connections) = &status.connections {
        writeln!(
            out,
            "connections:    {} open, peak {} (outgoing)",
            number(connections.open, ""),
            number(connections.peak, "")
        )?;
    }
    writeln!(
        out,
        "current app:    {}",
        match &status.current_app {
            Some(app) => printable(app),
            None => "none".to_string(),
        }
    )?;
    writeln!(out, "config:         {}", text(&status.config_state))?;
    if let Some(update) = &status.update {
        writeln!(out, "release:        {}", text(&update.version))?;
        writeln!(out, "updates:        {}", text(&update.state))?;
    }
    if let Some(error) = &status.config_error {
        writeln!(out, "config error:   {}", printable(error))?;
    }
    Ok(())
}

/// Write each log line as `[seconds] text`, or as one JSON object per line.
pub fn log_lines(out: &mut dyn Write, page: &LogPage, json: bool) -> io::Result<()> {
    for line in &page.lines {
        if json {
            json_line(out, &to_value(line)?)?;
        } else {
            writeln!(out, "[{:>6}s] {}", line.t, printable(&line.text))?;
        }
    }
    Ok(())
}

/// A marker in a log stream: `text` for people, `{"event": kind, "lines": n}` for scripts.
pub fn event(
    out: &mut dyn Write,
    text: &str,
    json: bool,
    kind: &str,
    lines: u64,
) -> io::Result<()> {
    if json {
        json_line(out, &json!({"event": kind, "lines": lines}))
    } else {
        writeln!(out, "{text}")
    }
}

/// Write the app list, one entry per line, or as JSON.
pub fn entries(out: &mut dyn Write, list: &[Entry], json: bool) -> io::Result<()> {
    if json {
        return json_line(out, &to_value(list)?);
    }
    for entry in list {
        match &entry.name {
            Some(name) => writeln!(out, "{}  {}", printable(name), printable(&entry.kind))?,
            None => writeln!(
                out,
                "[{}]  {}  (no name)",
                entry.position,
                printable(&entry.kind)
            )?,
        }
    }
    Ok(())
}

/// Write the boards found, one per line, or `no boards found`; as JSON when asked.
pub fn boards(out: &mut dyn Write, list: &[Board], json: bool) -> io::Result<()> {
    if json {
        return json_line(out, &to_value(list)?);
    }
    if list.is_empty() {
        return writeln!(out, "no boards found");
    }
    for b in list {
        writeln!(out, "{}  {}  {}", b.hostname, b.address, b.port)?;
    }
    Ok(())
}

/// Report that a change was applied and the board is back, with its configuration state.
pub fn applied(out: &mut dyn Write, config_state: &str, json: bool) -> io::Result<()> {
    if json {
        json_line(out, &json!({"applied": true, "config_state": config_state}))
    } else {
        writeln!(out, "applied; the board is back, config: {config_state}")
    }
}

/// Report an error on `err`, as JSON when asked.
pub fn error(err: &mut dyn Write, error: &Error, json: bool) -> io::Result<()> {
    if json {
        let value = match error {
            Error::Board(matrix_core::Error::Invalid(errors)) => json!({"errors": errors}),
            other => json!({"error": other.to_string()}),
        };
        json_line(err, &value)
    } else {
        writeln!(err, "error: {error}")
    }
}
