//! The CEO chats a sheet's buttons type into: herdr's sessions on this Mac, read and typed in, and the clipboard when
//! no chat can be. The standard library alone, so `rustc` builds it without Cargo or Tauri. These are the only herdr
//! calls the app makes, each run as one program with its arguments (no shell), and each with the caller's
//! HERDR_SESSION, HERDR_PANE_ID and HERDR_SOCKET_PATH removed: a herdr call made from inside a pane would aim at that
//! pane's own session. A line is typed on a chat's input line and never sent: no key is pressed here, the owner
//! presses Enter in the chat himself. Nothing is parsed here either: the page's `talk.js` reads what herdr printed.
use crate::feed::quote;
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

const CALLERS: [&str; 3] = ["HERDR_SESSION", "HERDR_PANE_ID", "HERDR_SOCKET_PATH"];
const HOMEBREW: &str = "/opt/homebrew/bin/herdr";

/// The first herdr that exists of Homebrew's, `/usr/local/bin`'s, then each PATH folder's; else Homebrew's, whose
/// failure to run is then said. The app started from Finder has no `/opt/homebrew/bin` on its PATH.
pub fn herdr() -> PathBuf {
    let path = std::env::var_os("PATH").unwrap_or_default();
    [PathBuf::from(HOMEBREW), PathBuf::from("/usr/local/bin/herdr")].into_iter()
        .chain(std::env::split_paths(&path).filter(|dir| dir.is_absolute()).map(|dir| dir.join("herdr")))
        .find(|one| one.is_file())
        .unwrap_or_else(|| PathBuf::from(HOMEBREW))
}

/// herdr run with args outside the caller's session: what it printed, or why not (its exit and its stderr's last line).
fn call(herdr: &Path, args: &[&str]) -> Result<String, String> {
    let mut command = Command::new(herdr);
    command.args(args).stdin(Stdio::null());
    for name in CALLERS {
        command.env_remove(name);
    }
    let out = command.output().map_err(|why| match why.kind() {
        std::io::ErrorKind::NotFound => format!("herdr is not at {}", herdr.display()),
        _ => format!("herdr at {} cannot be run: {why}", herdr.display()),
    })?;
    if out.status.success() {
        return String::from_utf8(out.stdout).map_err(|_| format!("herdr {} printed what is not UTF-8", args.join(" ")));
    }
    let stderr = String::from_utf8_lossy(&out.stderr);
    let last = stderr.lines().map(str::trim).filter(|line| !line.is_empty()).last().unwrap_or("");
    let exit = out.status.code().map_or("was stopped by a signal".to_string(), |code| format!("exited {code}"));
    let what = if args[0] == "--session" { &args[2..4] } else { &args[..2] };  // `agent send`, never the text typed
    Err(format!("herdr {} {exit}{}", what.join(" "), if last.is_empty() { String::new() } else { format!(": {last}") }))
}

/// `{"fleet": <home/fleet.json's text, or null>, "sessions": [{"session", "agents"} or {"session", "error"}, ...],
/// "error": <why, or "">}`: `herdr session list` once, then `agent list` in each running session named `ceo-...`, in
/// the table's order, each output kept as the text herdr printed. With no herdr, no sessions and the error says why.
pub fn panes(herdr: &Path, home: &Path) -> String {
    let fleet = fs::read_to_string(home.join("fleet.json")).map_or_else(|_| "null".to_string(), |text| quote(&text));
    let (sessions, error) = match call(herdr, &["session", "list"]) {
        Err(why) => (Vec::new(), why),
        Ok(table) => (table.lines().filter_map(running_ceo).map(|name| match call(herdr, &["--session", name, "agent", "list"]) {
            Ok(agents) => format!("{{\"session\":{},\"agents\":{}}}", quote(name), quote(&agents)),
            Err(why) => format!("{{\"session\":{},\"error\":{}}}", quote(name), quote(&why)),
        }).collect(), String::new()),
    };
    format!("{{\"fleet\":{fleet},\"sessions\":[{}],\"error\":{}}}", sessions.join(","), quote(&error))
}

/// A line of `herdr session list`'s table naming a running session whose name starts `ceo-`: that name.
fn running_ceo(line: &str) -> Option<&str> {
    let mut cells = line.split_whitespace();
    let (name, state) = (cells.next()?, cells.next()?);
    (name.starts_with("ceo-") && state == "running").then_some(name)
}

/// Whether text is a CEO's session name: `ceo-` and then letters, digits, `.`, `_` or `-`, with no `..`.
fn is_session(text: &str) -> bool {
    text.strip_prefix("ceo-").is_some_and(|rest| !rest.is_empty() && !text.contains("..")
        && rest.chars().all(|ch| ch.is_ascii_alphanumeric() || "._-".contains(ch)))
}

/// Whether text is a herdr target: letters, digits, `_`, `:`, `.` or `-`, and no leading `-` herdr would read as an option.
fn is_target(text: &str) -> bool {
    !text.is_empty() && !text.starts_with('-') && text.chars().all(|ch| ch.is_ascii_alphanumeric() || "_:.-".contains(ch))
}

/// Why text cannot be typed in a chat, if it cannot: a line break or carriage return typed there would send it, and so
/// may any other control character (C0, DEL, C1) or line separator.
fn untypable(text: &str) -> Option<&'static str> {
    if text.is_empty() {
        return Some("the message is empty");
    }
    if text.starts_with('-') {
        return Some("the message starts with -, which herdr would read as an option");
    }
    text.chars().any(|ch| ch.is_control() || ch == '\u{2028}' || ch == '\u{2029}')
        .then_some("the message holds a line break or another control character, which could send it")
}

/// text typed on the input line of the chat target in session, after focusing it there; never sent. A session, target
/// or text this refuses calls nothing.
pub fn type_in(herdr: &Path, session: &str, target: &str, text: &str) -> Result<(), String> {
    if !is_session(session) {
        return Err(format!("{} is not a CEO's herdr session", quote(session)));
    }
    if !is_target(target) {
        return Err(format!("{} is not a herdr pane", quote(target)));
    }
    if let Some(why) = untypable(text) {
        return Err(why.to_string());
    }
    call(herdr, &["--session", session, "agent", "focus", target])?;
    call(herdr, &["--session", session, "agent", "send", target, text]).map(|_| ())
}

/// text handed to pbcopy on its standard input, so the owner can paste it himself.
pub fn copy(pbcopy: &Path, text: &str) -> Result<(), String> {
    let mut child = Command::new(pbcopy).stdin(Stdio::piped()).stdout(Stdio::null()).stderr(Stdio::piped()).spawn()
        .map_err(|why| format!("{} cannot be run: {why}", pbcopy.display()))?;
    let wrote = child.stdin.take().map(|mut stdin| stdin.write_all(text.as_bytes()));
    let out = child.wait_with_output().map_err(|why| format!("{} did not finish: {why}", pbcopy.display()))?;
    let stderr = String::from_utf8_lossy(&out.stderr);
    let last = stderr.lines().map(str::trim).filter(|line| !line.is_empty()).last().unwrap_or("");
    match (out.status.code(), wrote) {
        (Some(0), Some(Ok(()))) => Ok(()),
        (Some(0), _) => Err(format!("{} did not take the whole message", pbcopy.display())),
        (code, _) => Err(format!("{} {}{}", pbcopy.display(), code.map_or("was stopped by a signal".to_string(), |c| format!("exited {c}")),
                                 if last.is_empty() { String::new() } else { format!(": {last}") })),
    }
}
