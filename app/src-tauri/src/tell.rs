//! What the app asks of a project's kernel: `python <kernel>/tools/reach.py <args>`, which runs, for a line to its CEO,
//! the kernel's `ceo.py tell` where the project lives. The standard library alone, so `rustc` compiles it without Cargo
//! or Tauri; no shell between, so each argument reaches the program whole.
use std::path::Path;
use std::process::{Command, Stdio};

/// What `python <tool> <args>` printed, with `CEO_HOME` set to home and stdin null; else (how it ended, its last stderr
/// line). The app's one runner of the kernel's tools that hands back their whole stdout.
pub fn run(python: &Path, tool: &Path, home: &Path, args: &[&str]) -> Result<String, (String, Option<String>)> {
    let done = Command::new(python).arg(tool).args(args).env("CEO_HOME", home).stdin(Stdio::null()).output()
        .map_err(|why| (format!("{} could not start: {why}", python.display()), None))?;
    if done.status.success() {
        return Ok(String::from_utf8_lossy(&done.stdout).into_owned());
    }
    let code = done.status.code().map_or_else(|| "by a signal".to_string(), |code| code.to_string());
    let err = String::from_utf8_lossy(&done.stderr).into_owned();
    Err((format!("exited {code}"), err.lines().rev().map(str::trim).find(|line| !line.is_empty()).map(String::from)))
}
