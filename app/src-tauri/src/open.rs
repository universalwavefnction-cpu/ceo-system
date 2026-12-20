//! A need's one link, or a file a member made, opened by the Mac's own `open`: the standard library alone, so `rustc`
//! compiles it without Cargo or Tauri. Only a one-line web link or an absolute path to an existing regular file goes:
//! anything else is refused before a program runs, and the program gets it as its one argument, with no shell between.
use std::path::Path;
use std::process::Command;

/// The longest link opened, in characters.
const LONGEST: usize = 2000;

/// `url` opened by `program`, or why not: a refused link, a program that cannot start, or its failure as it said it.
pub fn open(program: &Path, url: &str) -> Result<(), String> {
    let rest = url.strip_prefix("https://").or_else(|| url.strip_prefix("http://"));
    let plain = !url.chars().any(|ch| ch.is_whitespace() || ch.is_control());
    if !matches!(rest, Some(rest) if !rest.is_empty()) || !plain || url.chars().count() > LONGEST {
        return Err(format!("only a one-line http:// or https:// link of at most {LONGEST} characters opens"));
    }
    run(program, url)
}

/// The file at `path` opened by `program`, or why not: anything but an absolute path to an existing regular file is
/// refused before it runs; else it fails as `open` does.
pub fn open_file(program: &Path, path: &str) -> Result<(), String> {
    let file = Path::new(path);
    if !file.is_absolute() || !std::fs::metadata(file).map_or(false, |meta| meta.is_file()) {
        return Err(format!("only an absolute path to an existing file opens, not {path:?}"));
    }
    run(program, path)
}

/// `program what`, with no shell: Ok once it exits 0, else how it failed as it said it.
fn run(program: &Path, what: &str) -> Result<(), String> {
    let done = Command::new(program).arg(what).output()
        .map_err(|why| format!("{} could not start: {why}", program.display()))?;
    if done.status.success() {
        return Ok(());
    }
    let said = String::from_utf8_lossy(&done.stderr).trim().to_string();
    Err(format!("{} failed ({}){}", program.display(), done.status, if said.is_empty() { String::new() } else { format!(": {said}") }))
}
