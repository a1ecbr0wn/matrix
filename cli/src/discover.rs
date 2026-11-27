//! Finding boards on the local network, and choosing one.

use std::collections::BTreeSet;
use std::net::IpAddr;
use std::time::{Duration, Instant};

use mdns_sd::{ServiceDaemon, ServiceEvent};
use serde::Serialize;

use crate::client::Error;

/// The service every matrix display advertises.
pub const SERVICE: &str = "_matrix-display._tcp.local.";
/// How long a browse listens.
pub const BROWSE_TIME: Duration = Duration::from_secs(3);

/// A board found by discovery: its advertised host name, the address it resolved to and its port.
#[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord, Serialize)]
pub struct Board {
    pub hostname: String,
    pub address: String,
    pub port: u16,
}

impl Board {
    /// The board's base URL, with an IPv6 address in brackets.
    pub fn url(&self) -> String {
        if self.address.contains(':') {
            format!("http://[{}]:{}", self.address, self.port)
        } else {
            format!("http://{}:{}", self.address, self.port)
        }
    }
}

/// The URL to use: the configured one, else the only board found (returned too, so the choice can be shown).
/// `find` runs only when no URL is configured.
pub fn pick_url(
    configured: Option<String>,
    find: impl FnOnce() -> Vec<Board>,
) -> Result<(String, Option<Board>), Error> {
    if let Some(url) = configured {
        return Ok((url, None));
    }
    let mut boards = find();
    match boards.len() {
        0 => Err(Error::User(
            "no url is set and no board was found; pass --url, set MATRIXCTL_URL, or set `url` in the settings file".into(),
        )),
        1 => {
            let board = boards.remove(0);
            Ok((board.url(), Some(board)))
        }
        _ => {
            let listed: Vec<String> =
                boards.iter().map(|b| format!("  {}  {}:{}", b.hostname, b.address, b.port)).collect();
            Err(Error::User(format!(
                "several boards were found, choose one with --url or the `url` setting:\n{}",
                listed.join("\n")
            )))
        }
    }
}

/// Browse for `duration` and return the boards that resolved, sorted and without duplicates.
///
/// Each board takes its IPv4 address when it has one, else its IPv6 address. Returns no boards when the mDNS daemon
/// cannot start.
pub fn browse(duration: Duration) -> Vec<Board> {
    let Ok(daemon) = ServiceDaemon::new() else {
        return Vec::new();
    };
    let Ok(receiver) = daemon.browse(SERVICE) else {
        return Vec::new();
    };
    let deadline = Instant::now() + duration;
    let mut found = BTreeSet::new();
    while let Some(left) = deadline.checked_duration_since(Instant::now()) {
        match receiver.recv_timeout(left) {
            Ok(ServiceEvent::ServiceResolved(info)) => {
                let mut addresses: Vec<IpAddr> = info
                    .get_addresses()
                    .iter()
                    .map(|a| a.to_ip_addr())
                    .collect();
                addresses.sort_by_key(|a| a.is_ipv6());
                if let Some(address) = addresses.first() {
                    found.insert(Board {
                        hostname: info.get_hostname().trim_end_matches('.').to_string(),
                        address: address.to_string(),
                        port: info.get_port(),
                    });
                }
            }
            Ok(_) => {}
            Err(_) => break,
        }
    }
    let _ = daemon.shutdown();
    found.into_iter().collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn board(host: &str, address: &str) -> Board {
        Board {
            hostname: host.into(),
            address: address.into(),
            port: 5000,
        }
    }

    #[test]
    fn a_configured_url_is_used_without_browsing() {
        let (url, found) =
            pick_url(Some("http://x:1".into()), || panic!("must not browse")).unwrap();
        assert_eq!((url.as_str(), found), ("http://x:1", None));
    }

    #[test]
    fn none_found_is_an_error() {
        assert!(pick_url(None, Vec::new).is_err());
    }

    #[test]
    fn one_found_is_used() {
        let (url, found) =
            pick_url(None, || vec![board("matrix-display.local", "192.168.1.9")]).unwrap();
        assert_eq!(url, "http://192.168.1.9:5000");
        assert_eq!(found, Some(board("matrix-display.local", "192.168.1.9")));
    }

    #[test]
    fn several_found_are_listed() {
        let message = pick_url(None, || {
            vec![board("a.local", "10.0.0.1"), board("b.local", "10.0.0.2")]
        })
        .unwrap_err()
        .to_string();
        assert!(
            message.contains("a.local")
                && message.contains("10.0.0.2")
                && message.contains("--url"),
            "{message}"
        );
    }

    #[test]
    fn an_ipv6_address_is_bracketed() {
        assert_eq!(board("h", "fe80::1").url(), "http://[fe80::1]:5000");
    }
}
