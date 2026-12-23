//! What he says, heard on this Mac: the helper beside the app's own binary (listen/listen.swift) prints one JSON line for each change, and each goes on
//! as it is. One microphone for the whole app, by turns: whoever takes the next turn ends the one who listens or still starts. The helper hangs on its
//! input: once that closes, by us or with the app however it ends, it lets go of the microphone, prints its last words and is gone. The standard
//! library alone, so `rustc` compiles it without Cargo or Tauri.
use std::sync::{atomic::{AtomicU32, Ordering::SeqCst}, mpsc::{channel, RecvTimeoutError::Disconnected}};
use std::{io::{BufRead, BufReader}, path::Path, process::{Command, Stdio}, time::{Duration, Instant}};

static TURN: AtomicU32 = AtomicU32::new(0);
/// The next turn, for a start and for a stop alike: it ends the one before it.
pub fn next() -> u32 { TURN.fetch_add(1, SeqCst) + 1 }

/// Runs the helper for turn `me` and hands each of its lines to `say`, last of all why it is over: "silence", after `quiet` without a new word; "limit",
/// after `limit` in all; else "done". A helper still there `grace` after its input closed is killed.
pub fn listen(helper: &Path, args: &[&str], [quiet, limit, grace]: [Duration; 3], me: u32, say: impl Fn(&str)) {
    let over = |why: &str| say(&format!("{{\"over\":\"{why}\"}}"));
    if TURN.load(SeqCst) != me { return over("done"); } // the press that ends it came along with the first one: the microphone is never opened
    let started = Command::new(helper).args(args).stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null()).spawn();
    let Ok(mut child) = started else { say(r#"{"error":"helper"}"#); return over("done"); };
    let ((tell, lines), mut input, output) = (channel(), child.stdin.take(), child.stdout.take().map(BufReader::new));
    std::thread::spawn(move || output.into_iter().flat_map(|out| out.split(b'\n')).map_while(Result::ok).try_for_each(|line| tell.send(line)));
    // heard: when the newest word came. None until it listens: neither the Mac's question whether it may nor the fetching of a language is a silence.
    let (begun, mut heard, mut last, mut end) = (Instant::now(), None::<Instant>, Vec::new(), None::<(&str, Instant)>);
    while !end.is_some_and(|(_, at)| at.elapsed() >= grace) {
        let silent = heard.is_some_and(|at| at.elapsed() >= quiet);
        let why = if TURN.load(SeqCst) != me { "done" } else if begun.elapsed() >= limit { "limit" } else if silent { "silence" } else { "" };
        if end.is_none() && !why.is_empty() { (input, end) = (None, Some((why, Instant::now()))); }
        let next = lines.recv_timeout(Duration::from_millis(20));
        if next == Err(Disconnected) { break; }
        let Ok(line) = next else { continue };
        let mut letters = line.clone();
        letters.sort(); // Swift writes the fields of the same line now in one order, now in the other: the same half-heard word is no new one
        if line == br#"{"state":"fetching"}"# { heard = None; } else if letters != last { heard = Some(Instant::now()); }
        last = letters;
        say(&String::from_utf8_lossy(&line));
    }
    let _ = (drop(input), child.kill(), child.wait());
    if end.is_none() && last.is_empty() { say(r#"{"error":"helper"}"#); } // it is there, yet it ended before it said a thing: this Mac cannot run it
    over(end.map_or("done", |(why, _)| why));
}
