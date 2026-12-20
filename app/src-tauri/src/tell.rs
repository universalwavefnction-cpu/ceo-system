//! The owner's one line to a CEO, and its thread read back: `python <kernel>/tools/reach.py tell|thread …`, which runs
//! the kernel's `ceo.py tell` where the project lives. The standard library alone, so `rustc` compiles it without Cargo
//! or Tauri; no shell between, so each argument reaches the program whole.
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

/// The kernel checkout `tools/app.sh` names in `<home>/app-kernel`: one absolute path whose `tools/reach.py` is a file.
pub fn kernel(home: &Path) -> Result<PathBuf, String> {
    let text = std::fs::read_to_string(home.join("app-kernel")).unwrap_or_default();
    let path = PathBuf::from(text.trim_end_matches(|ch| ch == '\n' || ch == '\r'));
    if path.is_absolute() && path.join("tools/reach.py").is_file() {
        return Ok(path);
    }
    Err("the app does not know its kernel: build it with tools/app.sh".into())
}

/// What `reach.py <args>` printed, run by python with `CEO_HOME` set to home; else its last stderr line, with its exit.
pub fn reach(python: &Path, home: &Path, args: &[&str]) -> Result<String, String> {
    run(python, &kernel(home)?.join("tools/reach.py"), home, args).map_err(|(how, last)| match last {
        Some(last) => format!("{how}: {last}"),
        None => how,
    })
}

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
