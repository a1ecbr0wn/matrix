//! `matrixctl update cli [VERSION]`: replace this tool with a release from the project's GitHub releases.

use std::io::Write;
use std::path::PathBuf;

use serde_json::json;

use crate::client::Error;
use crate::output::{json_line, printable};
use crate::release_notice;

/// The GitHub account that owns the releases.
const REPO_OWNER: &str = "a1ecbr0wn";
/// The GitHub repository that holds the releases.
const REPO_NAME: &str = "matrix";
/// The tool's file name in a release archive, and in the install directory.
const BIN_NAME: &str = "matrixctl";
/// The end of the archive's name for this platform. A release also lists a `.md5` and a `.sha` file for each target
/// whose names contain the target too and sort first, so the archive is picked by this text in its name. The crate
/// matches it anywhere in the name, so `install` also checks that the name it picked ends with it.
const ARCHIVE_ENDING: &str = if cfg!(windows) { ".zip" } else { ".tar.gz" };

/// Where releases come from and how one is installed, so that tests do not need the network.
pub trait Installer {
    /// The newest release as a tag such as `v0.5.0`, or why there is none.
    fn latest(&self) -> Result<String, Error>;
    /// Replace the running tool with the release `tag` (such as `v0.5.0`), whether it is newer or older. The tool is
    /// left as it was when this fails.
    fn install(&self, tag: &str) -> Result<(), Error>;
}

/// The installer that reads the GitHub releases and replaces an executable.
pub struct GithubInstaller {
    api_base: Option<String>,
    install_path: Option<PathBuf>,
}

impl GithubInstaller {
    /// An installer for the real releases that replaces the running executable.
    ///
    /// `api_base` is another GitHub API address to use in place of `https://api.github.com` and `install_path` is a
    /// file to replace in place of the running executable; both are for tests.
    pub fn new(api_base: Option<String>, install_path: Option<PathBuf>) -> Self {
        GithubInstaller {
            api_base,
            install_path,
        }
    }
}

/// Turns an error from the update crate into a user-facing error, with its message cleaned for printing.
fn failed(error: self_update::errors::Error) -> Error {
    Error::User(format!(
        "cannot update matrixctl: {}",
        printable(&error.to_string())
    ))
}

impl Installer for GithubInstaller {
    /// The highest release among the repository's releases, as a tag such as `v0.5.0`. Tags that are not
    /// `vMAJOR.MINOR.PATCH` (a leading `v` is optional) are ignored. GitHub's pre-release flag is not read, so a
    /// release counts whatever its flag. Errors when the lookup fails or no release qualifies.
    fn latest(&self) -> Result<String, Error> {
        let mut list = self_update::backends::github::ReleaseList::configure();
        list.repo_owner(REPO_OWNER).repo_name(REPO_NAME);
        if let Some(base) = &self.api_base {
            list.api_base_url(base);
        }
        let releases = list.build().map_err(failed)?.fetch().map_err(failed)?;
        releases
            .into_vec()
            .iter()
            .filter_map(|release| release_notice::parse(release.version()))
            .max()
            .map(release_notice::tag)
            .ok_or_else(|| Error::User("no release of matrixctl was found".into()))
    }

    /// Download the release's archive for this platform, check it against the SHA-256 digest GitHub records for it,
    /// and replace the executable with the tool inside. Refused before any download when the release has no archive
    /// for this platform, when its name does not end in `ARCHIVE_ENDING` (`.tar.gz`, or `.zip` on Windows), or when
    /// GitHub records no digest for it (releases before mid-2025 may have none), so the download cannot be checked.
    fn install(&self, tag: &str) -> Result<(), Error> {
        let mut update = self_update::backends::github::Update::configure();
        update
            .repo_owner(REPO_OWNER)
            .repo_name(REPO_NAME)
            .bin_name(BIN_NAME)
            .current_version(env!("CARGO_PKG_VERSION"))
            .release_tag(tag)
            .asset_identifier(ARCHIVE_ENDING)
            .verify_release_digest(true)
            .no_confirm(true)
            .show_output(false)
            .show_download_progress(false);
        if let Some(base) = &self.api_base {
            update.api_base_url(base);
        }
        if let Some(path) = &self.install_path {
            update.bin_install_path(path);
        }
        let updater = update.build().map_err(failed)?;
        let release = updater.get_release_version(tag).map_err(failed)?;
        let asset = release
            .asset_for(self_update::get_target(), Some(ARCHIVE_ENDING))
            .ok_or_else(|| {
                Error::User(format!("release {tag} has no archive for this platform"))
            })?;
        if !asset.name().ends_with(ARCHIVE_ENDING) {
            return Err(Error::User(format!(
                "release {tag} has no {ARCHIVE_ENDING} archive for this platform"
            )));
        }
        if asset.digest().is_none() {
            return Err(Error::User(format!(
                "release {tag} records no digest for its archive, so the download cannot be checked; not installing"
            )));
        }
        updater.update().map_err(failed)?;
        Ok(())
    }
}

/// What came of the command.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Outcome {
    /// A newer release was installed.
    Updated,
    /// The tool is already at the release asked for, or at the latest.
    UpToDate,
    /// An older release was installed because the user asked for it.
    Downgraded,
}

impl Outcome {
    /// The word JSON output uses for the outcome.
    fn word(self) -> &'static str {
        match self {
            Outcome::Updated => "updated",
            Outcome::UpToDate => "up_to_date",
            Outcome::Downgraded => "downgraded",
        }
    }
}

/// The error for a failed write to `out`.
fn io_error(e: std::io::Error) -> Error {
    Error::User(format!("cannot write output: {e}"))
}

/// Install the latest release, or the one named, in place of this tool, and say what was done.
///
/// `installer` finds and installs releases, `current` is this tool's release (such as `0.4.1`), `requested` is the
/// release the user named (`v0.5.0` or `0.5.0`) or `None` for the latest, `json` chooses JSON output over text, and
/// `out` receives the one-line result. The latest release is installed only when it is newer than `current`; a named
/// release is installed whatever its order, and is reported as a downgrade when it is older. A release that is not
/// `vMAJOR.MINOR.PATCH` is an error before anything is fetched, so that text never reaches a URL. Nothing is
/// installed when the tool is already at the release.
///
/// Returns `Ok` once the result is written to `out`, or the error that stopped the command.
pub fn run(
    installer: &dyn Installer,
    current: &str,
    requested: Option<&str>,
    json: bool,
    out: &mut dyn Write,
) -> Result<(), Error> {
    let running = release_notice::parse(current)
        .ok_or_else(|| Error::User("this build of matrixctl has no release number".into()))?;
    let (wanted, named) = match requested {
        Some(text) => {
            let release = release_notice::parse(text).ok_or_else(|| {
                Error::User(format!(
                    "{} is not a release such as v0.5.0",
                    printable(text)
                ))
            })?;
            (release, true)
        }
        None => {
            let latest = installer.latest()?;
            let release = release_notice::parse(&latest).ok_or_else(|| {
                Error::User(format!(
                    "the latest release, {}, is not a release number",
                    printable(&latest)
                ))
            })?;
            (release, false)
        }
    };
    let outcome = if wanted == running || (!named && wanted < running) {
        Outcome::UpToDate
    } else {
        installer.install(&release_notice::tag(wanted))?;
        if wanted > running {
            Outcome::Updated
        } else {
            Outcome::Downgraded
        }
    };
    let from = release_notice::tag(running);
    let to = if outcome == Outcome::UpToDate {
        from.clone()
    } else {
        release_notice::tag(wanted)
    };
    if json {
        let result = json!({ "cli": { "from": from, "to": to, "result": outcome.word() } });
        return json_line(out, &result).map_err(io_error);
    }
    match outcome {
        Outcome::UpToDate => writeln!(out, "matrixctl is up to date: {from}"),
        Outcome::Updated => writeln!(out, "matrixctl updated: {from} -> {to}"),
        Outcome::Downgraded => writeln!(out, "matrixctl downgraded: {from} -> {to}"),
    }
    .map_err(io_error)
}

#[cfg(test)]
mod tests {
    use std::cell::RefCell;

    use super::*;

    /// An installer with a fixed latest release that records what it was asked to install.
    struct Fake {
        latest: Result<String, String>,
        install: Result<(), String>,
        installed: RefCell<Vec<String>>,
    }

    impl Fake {
        /// A fake whose latest release is `latest` and whose installs succeed.
        fn at(latest: &str) -> Self {
            Fake {
                latest: Ok(latest.to_string()),
                install: Ok(()),
                installed: RefCell::new(Vec::new()),
            }
        }
    }

    impl Installer for Fake {
        fn latest(&self) -> Result<String, Error> {
            self.latest.clone().map_err(Error::User)
        }
        fn install(&self, tag: &str) -> Result<(), Error> {
            self.installed.borrow_mut().push(tag.to_string());
            self.install.clone().map_err(Error::User)
        }
    }

    /// Run the command and return its result and what it printed.
    fn go(
        fake: &Fake,
        current: &str,
        requested: Option<&str>,
        json: bool,
    ) -> (Result<(), Error>, String) {
        let mut out = Vec::new();
        let result = run(fake, current, requested, json, &mut out);
        (result, String::from_utf8(out).unwrap_or_default())
    }

    #[test]
    fn a_newer_latest_release_is_installed() {
        let fake = Fake::at("v0.5.0");
        let (result, out) = go(&fake, "0.4.1", None, false);
        assert!(result.is_ok());
        assert_eq!(out, "matrixctl updated: v0.4.1 -> v0.5.0\n");
        assert_eq!(*fake.installed.borrow(), vec!["v0.5.0".to_string()]);
    }

    #[test]
    fn the_latest_release_is_not_installed_when_the_tool_is_at_it_or_past_it() {
        for current in ["0.5.0", "0.6.0"] {
            let fake = Fake::at("v0.5.0");
            let (result, out) = go(&fake, current, None, false);
            assert!(result.is_ok());
            assert_eq!(out, format!("matrixctl is up to date: v{current}\n"));
            assert!(fake.installed.borrow().is_empty());
        }
    }

    #[test]
    fn a_named_release_is_installed_whether_it_is_newer_or_older() {
        let fake = Fake::at("v0.9.0");
        let (_, out) = go(&fake, "0.4.1", Some("v0.5.0"), false);
        assert_eq!(out, "matrixctl updated: v0.4.1 -> v0.5.0\n");
        let (_, out) = go(&fake, "0.5.0", Some("0.4.1"), false);
        assert_eq!(out, "matrixctl downgraded: v0.5.0 -> v0.4.1\n");
        assert_eq!(
            *fake.installed.borrow(),
            vec!["v0.5.0".to_string(), "v0.4.1".to_string()]
        );
    }

    #[test]
    fn a_named_release_is_not_looked_up_and_not_reinstalled_when_the_tool_is_at_it() {
        let mut fake = Fake::at("v0.9.0");
        fake.latest = Err("the latest release should not be asked for".into());
        let (result, out) = go(&fake, "0.5.0", Some("v0.5.0"), false);
        assert!(result.is_ok());
        assert_eq!(out, "matrixctl is up to date: v0.5.0\n");
        assert!(fake.installed.borrow().is_empty());
    }

    #[test]
    fn json_gives_the_releases_and_the_result() {
        let fake = Fake::at("v0.5.0");
        let (_, out) = go(&fake, "0.4.1", None, true);
        assert_eq!(
            out,
            "{\"cli\":{\"from\":\"v0.4.1\",\"result\":\"updated\",\"to\":\"v0.5.0\"}}\n"
        );
        let (_, out) = go(&fake, "0.5.0", None, true);
        assert_eq!(
            out,
            "{\"cli\":{\"from\":\"v0.5.0\",\"result\":\"up_to_date\",\"to\":\"v0.5.0\"}}\n"
        );
    }

    #[test]
    fn text_that_is_not_a_release_is_refused_before_anything_is_fetched() {
        for text in [
            "latest",
            "v1.2",
            "v1.2.3-rc1",
            "../../evil",
            "v1.2.3/../x",
            "\u{1b}[31mv9.0.0",
        ] {
            let mut fake = Fake::at("v0.5.0");
            fake.latest = Err("must not be asked".into());
            let (result, out) = go(&fake, "0.4.1", Some(text), false);
            let message = result.err().map(|e| e.to_string()).unwrap_or_default();
            assert!(
                message.ends_with("is not a release such as v0.5.0"),
                "{text:?}: {message}"
            );
            assert!(!message.contains('\u{1b}'), "{message:?}");
            assert!(out.is_empty());
            assert!(fake.installed.borrow().is_empty());
        }
    }

    #[test]
    fn a_failed_lookup_or_install_is_an_error_that_prints_nothing() {
        let mut fake = Fake::at("v0.5.0");
        fake.latest = Err("no network".into());
        let (result, out) = go(&fake, "0.4.1", None, false);
        assert_eq!(
            result.err().map(|e| e.to_string()),
            Some("no network".into())
        );
        assert_eq!(out, "");

        let mut fake = Fake::at("v0.5.0");
        fake.install = Err("cannot write /usr/bin/matrixctl".into());
        let (result, out) = go(&fake, "0.4.1", None, false);
        assert_eq!(
            result.err().map(|e| e.to_string()),
            Some("cannot write /usr/bin/matrixctl".into())
        );
        assert_eq!(out, "");
    }

    #[test]
    fn a_tool_with_no_release_number_cannot_say_what_is_newer() {
        let fake = Fake::at("v0.5.0");
        let (result, out) = go(&fake, "0.5.0-dev", None, false);
        assert_eq!(
            result.err().map(|e| e.to_string()),
            Some("this build of matrixctl has no release number".into())
        );
        assert_eq!(out, "");
        assert!(fake.installed.borrow().is_empty());
    }

    #[test]
    fn a_latest_release_that_is_not_a_release_number_is_an_error() {
        let fake = Fake::at("nightly");
        let (result, _) = go(&fake, "0.4.1", None, false);
        assert_eq!(
            result.err().map(|e| e.to_string()),
            Some("the latest release, nightly, is not a release number".into())
        );
        assert!(fake.installed.borrow().is_empty());
    }
}
