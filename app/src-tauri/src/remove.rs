//! An intent or an old project removed on the owner's typed word: `python tools/reach.py drop <project> [<intent>]
//! --word <word>`, which runs the kernel's `ceo.py drop` where the project lives. The standard library alone, so `rustc`
//! compiles it without Cargo or Tauri. A name, path or word of the wrong shape is refused before a program runs, and
//! each goes to the program as one argument, with no shell between.
use std::ffi::OsString;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

fn last(bytes: &[u8]) -> Option<String> {
    String::from_utf8_lossy(bytes).lines().rev().map(str::trim).find(|line| !line.is_empty()).map(String::from)
}

fn plain(text: &str) -> bool {
    !text.is_empty() && text.chars().all(|ch| ch.is_ascii_alphanumeric() || "._-".contains(ch))
}

/// Why project, intent and word cannot be passed, or None.
fn refused(project: &str, intent: &str, word: &str) -> Option<String> {
    if !plain(project) || project.chars().count() > 64 || project.starts_with(['.', '-']) {
        return Some(format!("{project:?} is not the name of a project"));
    }
    let name = intent.strip_prefix("intents/").and_then(|rest| rest.strip_suffix(".md")).unwrap_or("");
    if !intent.is_empty() && (!plain(name) || name.chars().count() > 101 || !name.starts_with(|ch: char| ch.is_ascii_alphanumeric())) {
        return Some(format!("{intent:?} is not an intent path intents/<name>.md"));
    }
    if word.is_empty() || word.chars().count() > 32 || word.chars().any(|ch| ch.is_whitespace() || ch.is_control()) {
        return Some("the word is empty, longer than 32 characters, or holds a space or a control character".into());
    }
    None
}

/// The kernel's one sentence once `tool` removed it, or why not: a refusal here, or the last thing the run said.
pub fn remove(python: &Path, tool: &Path, project: &str, intent: &str, word: &str) -> Result<String, String> {
    if let Some(why) = refused(project, intent, word) {
        return Err(why);
    }
    let mut run = Command::new(python);
    run.arg(tool).arg("drop").arg(project);
    if !intent.is_empty() {
        run.arg(intent);
    }
    let done = run.arg("--word").arg(word).stdin(Stdio::null()).output()
        .map_err(|why| format!("{} could not start: {why}", python.display()))?;
    if done.status.success() {
        return Ok(last(&done.stdout).unwrap_or_default());
    }
    Err(last(&done.stderr).or_else(|| last(&done.stdout))
        .unwrap_or_else(|| format!("it ended with code {}", done.status.code().map_or("none".into(), |code| code.to_string()))))
}

/// The kernel's checkout, found when the app runs and never built into it (the bundle must hold no build path):
/// `$CEO_KERNEL` when set and not empty, else the absolute path `tools/app.sh` wrote to `kernel-checkout` in the CEO home.
pub fn kernel(set: Option<OsString>, ceo_home: &Path) -> Result<PathBuf, String> {
    if let Some(set) = set.filter(|one| !one.is_empty()) {
        return Ok(PathBuf::from(set));
    }
    let file = ceo_home.join("kernel-checkout");
    let text = std::fs::read_to_string(&file).unwrap_or_default();
    let path = PathBuf::from(text.strip_suffix('\n').unwrap_or(&text));
    if path.is_absolute() && path.join("tools/reach.py").is_file() {
        return Ok(path);
    }
    Err(format!("{} names no kernel checkout: run tools/app.sh from the kernel's checkout, or set CEO_KERNEL", file.display()))
}
