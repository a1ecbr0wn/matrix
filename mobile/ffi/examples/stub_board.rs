//! A stand-in for a board, for the Swift and Kotlin test programs: it answers with the shared API fixtures on a free
//! port of this computer, prints its URL, and runs until its standard input closes.
//!
//! It keeps the last configuration it is sent, and a save changes its boot id, as a reload of the board does. A reload
//! request does not, so that a program can cancel the wait for it.

use std::io::{BufRead, BufReader, Error, ErrorKind, Read, Write};
use std::net::{TcpListener, TcpStream};

/// The token the board accepts.
const TOKEN: &str = "stub-token-0123456789";

macro_rules! fixture {
    ($name:literal) => {
        include_str!(concat!(
            env!("CARGO_MANIFEST_DIR"),
            "/../../tests/fixtures/api_v1/",
            $name,
            ".json"
        ))
    };
}

/// What the test programs can change.
struct Board {
    config: String,
    saves: u32,
}

impl Board {
    /// The status and body for the request `method` to `path` with `body`: a 404 for a path it does not know, and a 422
    /// for a configuration to check that names the type `no-such-type`.
    fn answer(&mut self, method: &str, path: &str, body: String) -> (u16, String) {
        let answer = match (method, path) {
            ("GET", "/versions") => fixture!("versions"),
            ("GET", "/v1/status") => return (200, self.status()),
            ("GET", "/v1/config") => return (200, self.config.clone()),
            ("POST", "/v1/config/validate") if body.contains("no-such-type") => {
                return (422, fixture!("validate_422").to_string());
            }
            ("POST", "/v1/config/validate") => fixture!("validate_ok"),
            ("PUT", "/v1/config") => {
                self.config = body;
                self.saves += 1;
                fixture!("put_ok")
            }
            ("POST", "/v1/reload") => return (202, fixture!("reload").to_string()),
            ("GET", "/v1/log") => fixture!("log"),
            _ => return (404, fixture!("not_found_404").to_string()),
        };
        (200, answer.to_string())
    }

    /// The status fixture, with a boot id that differs after each save.
    fn status(&self) -> String {
        fixture!("status").replacen("\"boot\": \"", &format!("\"boot\": \"{}", self.saves), 1)
    }
}

/// Read one request from `stream`: its method, path without the query, bearer token and body.
fn read_request(stream: &TcpStream) -> Result<(String, String, String, String), Error> {
    let mut reader = BufReader::new(stream);
    let mut line = String::new();
    reader.read_line(&mut line)?;
    let mut words = line.split_whitespace();
    let (Some(method), Some(target)) = (words.next(), words.next()) else {
        return Err(ErrorKind::InvalidData.into());
    };
    let path = target.split('?').next().unwrap_or_default();
    let (mut token, mut length) = (String::new(), 0);
    loop {
        let mut header = String::new();
        reader.read_line(&mut header)?;
        let Some((name, value)) = header.trim_end().split_once(": ") else {
            break;
        };
        if name.eq_ignore_ascii_case("authorization") {
            token = value.trim_start_matches("Bearer ").to_string();
        } else if name.eq_ignore_ascii_case("content-length") {
            length = value.parse().map_err(|_| ErrorKind::InvalidData)?;
        }
    }
    let mut body = vec![0; length];
    reader.read_exact(&mut body)?;
    let body = String::from_utf8(body).map_err(|_| ErrorKind::InvalidData)?;
    Ok((method.to_string(), path.to_string(), token, body))
}

/// Answer one request on `stream` for `board`; without the token the answer is a 401 with no body.
fn serve(board: &mut Board, mut stream: TcpStream) -> Result<(), Error> {
    let (method, path, token, body) = read_request(&stream)?;
    let (status, answer) = if token == TOKEN {
        board.answer(&method, &path, body)
    } else {
        (401, String::new())
    };
    write!(
        stream,
        "HTTP/1.1 {status} X\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{answer}",
        answer.len()
    )
}

/// Print the URL, then answer requests until standard input closes.
fn main() -> Result<(), Error> {
    let listener = TcpListener::bind("127.0.0.1:0")?;
    println!("http://{}", listener.local_addr()?);
    std::thread::spawn(move || {
        let mut board = Board {
            config: fixture!("config_masked").to_string(),
            saves: 0,
        };
        for stream in listener.incoming().flatten() {
            if let Err(error) = serve(&mut board, stream) {
                eprintln!("stub board: {error}");
            }
        }
    });
    std::io::copy(&mut std::io::stdin(), &mut std::io::sink())?;
    Ok(())
}
