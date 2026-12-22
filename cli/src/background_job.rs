//! The background job that runs `matrixctl claude-usage` every five minutes: a launch agent on macOS and a systemd
//! user timer on Linux. Either belongs to the user, so it has the user's sign-in and this tool's settings.

use std::path::{Path, PathBuf};
use std::time::Duration;

use crate::client::Error;
use crate::config_edit::Sleeper;

/// The job's name to launchd and systemd, and the stem of its files.
const NAME: &str = "matrixctl-claude-usage";
const INTERVAL_S: u32 = 300;
/// How often, and how many times, to look whether launchd has let go of a job that was told to stop.
const STOP_POLL: Duration = Duration::from_millis(250);
const STOP_POLLS: u32 = 40;

/// Runs a program with its arguments, as `[program, argument, ...]`, and returns its output text or why it failed.
pub type RunFn = Box<dyn Fn(&[&str]) -> Result<String, String>>;

/// What starts the job on this computer.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum System {
    Launchd,
    Systemd,
}

impl System {
    /// The one this build is for, or `None` where a job cannot be installed.
    pub fn here() -> Option<System> {
        if cfg!(target_os = "macos") {
            Some(System::Launchd)
        } else if cfg!(target_os = "linux") {
            Some(System::Systemd)
        } else {
            None
        }
    }
}

/// What the job runs: the command with its arguments, and the `PATH` to run it with, since a job's own is shorter than
/// a shell's and `token_cmd` and `claude` may need the rest.
#[derive(Debug, Clone, PartialEq)]
pub struct Job {
    pub command: Vec<String>,
    pub path: String,
}

/// Installs and removes the job for one user.
pub struct Jobs<'a> {
    pub system: System,
    /// The user's home directory.
    pub home: PathBuf,
    /// `XDG_CONFIG_HOME`, when it is set; where systemd looks for the user's units.
    pub config_home: Option<PathBuf>,
    pub run: &'a dyn Fn(&[&str]) -> Result<String, String>,
    pub sleeper: &'a dyn Sleeper,
}

impl Jobs<'_> {
    /// Install the job, in place of one that is already there, and start it. Returns how to see its errors.
    pub fn install(&self, job: &Job) -> Result<String, Error> {
        let values = job.command.iter().chain([&job.path]);
        if values.flat_map(|v| v.chars()).any(char::is_control) {
            return Err(Error::User(
                "a path the background job needs contains a control character".into(),
            ));
        }
        match self.system {
            System::Launchd => {
                let log = self.home.join(format!("Library/Logs/{NAME}.log"));
                let plist = self.launch_agent();
                let domain = self.launchd_domain()?;
                self.stop_launch_agent(&domain)?;
                write(&log, None)?;
                write(&plist, Some(&launch_agent(job, text(&log)?)))?;
                self.call(&["launchctl", "bootstrap", &domain, text(&plist)?])?;
                Ok(format!("errors go to {}", log.display()))
            }
            System::Systemd => {
                let (service, timer) = self.units();
                write(&service, Some(&service_unit(job)))?;
                write(&timer, Some(&timer_unit()))?;
                let unit = format!("{NAME}.timer");
                self.call(&["systemctl", "--user", "daemon-reload"])?;
                self.call(&["systemctl", "--user", "enable", &unit])?;
                self.call(&["systemctl", "--user", "restart", &unit])?;
                Ok(format!("see its errors with: journalctl --user -u {NAME}"))
            }
        }
    }

    /// Stop the job and delete its files. Returns whether there was one.
    pub fn remove(&self) -> Result<bool, Error> {
        match self.system {
            System::Launchd => {
                self.stop_launch_agent(&self.launchd_domain()?)?;
                delete(&self.launch_agent())
            }
            System::Systemd => {
                let (service, timer) = self.units();
                if timer.exists() {
                    let unit = format!("{NAME}.timer");
                    self.call(&["systemctl", "--user", "disable", "--now", &unit])?;
                }
                let removed = [delete(&timer)?, delete(&service)?].contains(&true);
                if removed {
                    self.call(&["systemctl", "--user", "daemon-reload"])?;
                }
                Ok(removed)
            }
        }
    }

    fn launch_agent(&self) -> PathBuf {
        self.home.join(format!("Library/LaunchAgents/{NAME}.plist"))
    }

    /// The service and timer files.
    fn units(&self) -> (PathBuf, PathBuf) {
        // The XDG rules say to ignore a path that is not absolute.
        let config = match &self.config_home {
            Some(folder) if folder.is_absolute() => folder.clone(),
            _ => self.home.join(".config"),
        };
        let folder = config.join("systemd/user");
        (
            folder.join(format!("{NAME}.service")),
            folder.join(format!("{NAME}.timer")),
        )
    }

    /// launchd's name for the user's login session, such as `gui/501`.
    fn launchd_domain(&self) -> Result<String, Error> {
        Ok(format!("gui/{}", self.call(&["id", "-u"])?.trim()))
    }

    /// Unload the job if it is loaded, and wait until launchd has: loading it again before then fails.
    fn stop_launch_agent(&self, domain: &str) -> Result<(), Error> {
        let target = format!("{domain}/{NAME}");
        for _ in 0..STOP_POLLS {
            if (self.run)(&["launchctl", "print", &target]).is_err() {
                return Ok(());
            }
            // An error here says it is already stopping, which the next look will show.
            let _ = (self.run)(&["launchctl", "bootout", &target]);
            self.sleeper.sleep(STOP_POLL);
        }
        Err(Error::User(
            "the background job that is running did not stop".into(),
        ))
    }

    fn call(&self, command: &[&str]) -> Result<String, Error> {
        (self.run)(command).map_err(|e| Error::User(format!("`{}` failed: {e}", command.join(" "))))
    }
}

/// Write `contents` to `file`, making its folder if there is none. With no contents, only the folder is made.
fn write(file: &Path, contents: Option<&str>) -> Result<(), Error> {
    let failed = |e| Error::User(format!("cannot write {}: {e}", file.display()));
    if let Some(folder) = file.parent() {
        std::fs::create_dir_all(folder).map_err(failed)?;
    }
    match contents {
        Some(contents) => std::fs::write(file, contents).map_err(failed),
        None => Ok(()),
    }
}

/// Delete `file`; whether it was there.
fn delete(file: &Path) -> Result<bool, Error> {
    match std::fs::remove_file(file) {
        Ok(()) => Ok(true),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(false),
        Err(e) => Err(Error::User(format!(
            "cannot delete {}: {e}",
            file.display()
        ))),
    }
}

/// `path` as text, which the job's files need.
pub fn text(path: &Path) -> Result<&str, Error> {
    path.to_str()
        .ok_or_else(|| Error::User(format!("the path {} is not valid text", path.display())))
}

/// The launch agent's property list: the job now and then at every interval, with its errors in `log`.
fn launch_agent(job: &Job, log: &str) -> String {
    let arguments: String = job
        .command
        .iter()
        .map(|a| format!("        <string>{}</string>\n", xml(a)))
        .collect();
    format!(
        r#"<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>{NAME}</string>
    <key>ProgramArguments</key>
    <array>
{arguments}    </array>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>{path}</string>
    </dict>
    <key>RunAtLoad</key>
    <true/>
    <key>StartInterval</key>
    <integer>{INTERVAL_S}</integer>
    <key>StandardErrorPath</key>
    <string>{log}</string>
</dict>
</plist>
"#,
        path = xml(&job.path),
        log = xml(log),
    )
}

fn xml(text: &str) -> String {
    text.replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
}

/// The systemd service that runs the command once. The `:` before the command keeps `$` in it as it is.
fn service_unit(job: &Job) -> String {
    let command: Vec<String> = job.command.iter().map(|a| quoted(a)).collect();
    format!(
        "[Unit]\nDescription=Send Claude usage to the Matrix display\n\n[Service]\nType=oneshot\nEnvironment={}\nExecStart=:{}\nStandardOutput=null\n",
        quoted(&format!("PATH={}", job.path)),
        command.join(" ")
    )
}

/// The systemd timer that starts the service soon after it is itself started, and then at every interval.
fn timer_unit() -> String {
    format!(
        "[Unit]\nDescription=Send Claude usage to the Matrix display every five minutes\n\n[Timer]\nOnActiveSec=5\nOnUnitActiveSec={INTERVAL_S}\n\n[Install]\nWantedBy=timers.target\n"
    )
}

/// `text` in double quotes for a systemd unit, where `\`, `"` and `%` are special.
fn quoted(text: &str) -> String {
    let escaped = text
        .replace('\\', "\\\\")
        .replace('"', "\\\"")
        .replace('%', "%%");
    format!("\"{escaped}\"")
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::{Cell, RefCell};

    struct NoSleep;
    impl Sleeper for NoSleep {
        fn sleep(&self, _: Duration) {}
        fn now(&self) -> Duration {
            Duration::ZERO
        }
    }

    fn job() -> Job {
        Job {
            command: vec![
                "/home/a b/bin/matrixctl".into(),
                "claude-usage".into(),
                "--claude".into(),
                "/opt/R&D/100%/$x/\"claude\"".into(),
            ],
            path: "/usr/bin:/my tools".into(),
        }
    }

    /// Runs `test` with the jobs of `system` in an empty home, on a fake computer that starts with the job loaded or
    /// not, and returns the commands it was given.
    fn on(system: System, loaded: bool, test: impl Fn(&Jobs)) -> Vec<String> {
        let home = tempfile::tempdir().unwrap();
        let loaded = Cell::new(loaded);
        let log = RefCell::new(Vec::new());
        let run = |command: &[&str]| {
            log.borrow_mut().push(command[..2].join(" "));
            match command[..2] {
                ["id", "-u"] => return Ok("501\n".into()),
                ["launchctl", "print"] if !loaded.get() => return Err("not found".into()),
                ["launchctl", "bootout"] => loaded.set(false),
                ["launchctl", "bootstrap"] => {
                    assert!(!loaded.replace(true), "loaded twice");
                    assert_eq!(command[2], "gui/501");
                    assert!(Path::new(command[3]).exists());
                }
                _ => {}
            }
            Ok(String::new())
        };
        test(&Jobs {
            system,
            home: home.path().to_path_buf(),
            config_home: None,
            run: &run,
            sleeper: &NoSleep,
        });
        log.into_inner()
    }

    #[test]
    fn the_launch_agent_holds_the_command_the_path_and_the_interval() {
        let plist = launch_agent(&job(), "/Users/a/log");
        for want in [
            "<string>/home/a b/bin/matrixctl</string>",
            "<string>/opt/R&amp;D/100%/$x/\"claude\"</string>",
            "<string>/usr/bin:/my tools</string>",
            "<integer>300</integer>",
            "<string>/Users/a/log</string>",
        ] {
            assert!(plist.contains(want), "{plist}");
        }
    }

    #[test]
    fn the_systemd_units_quote_the_command_and_repeat() {
        let service = service_unit(&job());
        assert!(
            service.contains(
                r#"ExecStart=:"/home/a b/bin/matrixctl" "claude-usage" "--claude" "/opt/R&D/100%%/$x/\"claude\"""#
            ),
            "{service}"
        );
        assert!(
            service.contains(r#"Environment="PATH=/usr/bin:/my tools""#),
            "{service}"
        );
        assert!(timer_unit().contains("OnUnitActiveSec=300\n"));
    }

    #[test]
    fn installing_twice_replaces_the_launch_agent_and_removing_deletes_it() {
        let log = on(System::Launchd, false, |jobs| {
            jobs.install(&job()).unwrap();
            let mut other = job();
            other.command[0] = "/new/matrixctl".into();
            jobs.install(&other).unwrap();
            let plist = std::fs::read_to_string(jobs.launch_agent()).unwrap();
            assert!(plist.contains("/new/matrixctl"));
            assert!(jobs.remove().unwrap());
            assert!(!jobs.launch_agent().exists());
            assert!(!jobs.remove().unwrap());
        });
        let loads = log.iter().filter(|c| *c == "launchctl bootstrap").count();
        let unloads = log.iter().filter(|c| *c == "launchctl bootout").count();
        assert_eq!((loads, unloads), (2, 2));
    }

    #[test]
    fn a_loaded_launch_agent_whose_file_is_gone_is_still_stopped() {
        let log = on(System::Launchd, true, |jobs| {
            assert!(!jobs.remove().unwrap());
        });
        assert!(log.contains(&"launchctl bootout".to_string()));
    }

    #[test]
    fn installing_twice_replaces_the_systemd_timer_and_removing_deletes_it() {
        let log = on(System::Systemd, false, |jobs| {
            jobs.install(&job()).unwrap();
            jobs.install(&job()).unwrap();
            let (service, timer) = jobs.units();
            assert!(service.starts_with(jobs.home.join(".config/systemd/user")));
            assert!(service.exists() && timer.exists());
            assert!(jobs.remove().unwrap());
            assert!(!service.exists() && !timer.exists());
            assert!(!jobs.remove().unwrap());
        });
        // Three for each install and two for the first remove; the second has nothing to do.
        assert_eq!(log.len(), 8);
    }

    #[test]
    fn a_failed_command_is_named_and_a_control_character_is_refused() {
        let run = |_: &[&str]| Err("no bus".to_string());
        let home = tempfile::tempdir().unwrap();
        let jobs = Jobs {
            system: System::Systemd,
            home: home.path().to_path_buf(),
            config_home: Some("relative".into()),
            run: &run,
            sleeper: &NoSleep,
        };
        let error = jobs.install(&job()).unwrap_err().to_string();
        assert_eq!(error, "`systemctl --user daemon-reload` failed: no bus");
        let mut bad = job();
        bad.path = "/usr/bin\nExecStart=x".into();
        assert!(jobs.install(&bad).is_err());
    }
}
