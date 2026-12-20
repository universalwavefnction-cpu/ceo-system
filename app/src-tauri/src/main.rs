//! The CEO app: one window over the board's status files. Its command `feed` hands the page the board folder as it is
//! on disk, which the page's `model.js` reads; `open_link` opens a need's one web link with the Mac's `open`
//! (`open.rs`); `remove` runs the kernel's `tools/reach.py drop` on the word the owner typed (`remove.rs`); `tell` sends his line to a CEO
//! and `tell_thread` reads its thread, through `reach.py tell` and `reach.py thread` (`tell.rs`); `pin` leaves his pin on a part
//! of the screen with that part's CEO, through `reach.py pin`, which runs its `ceo.py pin`; `staff` lists a project's staff and
//! `staff_run` runs one member on his line, through `reach.py staff` and `reach.py staff-run` (`tell::run`); `staff_made`
//! opens what a member made (`reach.py made`, then `open::open_file`) and `staff_agent` opens a visible agent beside the
//! CEO (`reach.py agent`). Only the kernel changes anything.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod feed;
mod open;
mod remove;
mod tell;

use std::path::Path;

/// The board folder's status files, as one JSON string, read off the main thread.
#[tauri::command]
async fn feed() -> String {
    feed::feed(&feed::board_dir())
}

/// A need's link opened in the owner's browser; a refused link or a failed `open` is the page's to say.
#[tauri::command]
async fn open_link(url: String) -> Result<(), String> { open::open(Path::new("/usr/bin/open"), &url) }

/// An intent (`intents/<name>.md`) or, with intent "", an old project removed on the typed word: the kernel's one
/// sentence, or what refused it.
#[tauri::command]
async fn remove(project: String, intent: String, word: String) -> Result<String, String> {
    let kernel = remove::kernel(std::env::var_os("CEO_KERNEL"), &feed::ceo_home())?;
    remove::remove(Path::new("/usr/bin/python3"), &kernel.join("tools/reach.py"), &project, &intent, &word)
}

/// The owner's line to a project's CEO, opening a thread or in an open one: what it printed.
#[tauri::command]
async fn tell(ceo: String, thread: Option<String>, line: String) -> Result<String, String> {
    let mut args = vec!["tell", ceo.as_str()];
    args.extend(thread.as_deref().map(|id| ["--thread", id]).into_iter().flatten());
    args.extend(["--", line.as_str()]);
    tell::reach(Path::new("/usr/bin/python3"), &feed::ceo_home(), &args)
}

/// A thread, as `ceo.py tell --show <id>` prints it: one JSON object.
#[tauri::command]
async fn tell_thread(ceo: String, id: String) -> Result<String, String> {
    tell::reach(Path::new("/usr/bin/python3"), &feed::ceo_home(), &["thread", &ceo, &id])
}

/// The owner's pin on a part of the screen (its data-pin id), with the CEO of the part's project: what it printed, the
/// pin's number last.
#[tauri::command]
async fn pin(ceo: String, part: String, text: String) -> Result<String, String> {
    tell::reach(Path::new("/usr/bin/python3"), &feed::ceo_home(), &["pin", &ceo, "--where", &part, "--", &text])
}

/// `tools/reach.py <args>` of the kernel's checkout, as `remove` finds it: its whole stdout, or its last stderr line.
fn staff_reach(args: &[&str]) -> Result<String, String> {
    let kernel = remove::kernel(std::env::var_os("CEO_KERNEL"), &feed::ceo_home())?;
    tell::run(Path::new("/usr/bin/python3"), &kernel.join("tools/reach.py"), &feed::ceo_home(), args).map_err(|(how, last)| last.unwrap_or(how))
}

/// A project's staff, as `ceo.py staff --json` prints it: one JSON list.
#[tauri::command]
async fn staff(ceo: String) -> Result<String, String> { staff_reach(&["staff", &ceo]) }

/// The owner's line to one member of a project's staff, run to its end: the run's last line.
#[tauri::command]
async fn staff_run(ceo: String, name: String, line: String) -> Result<String, String> {
    staff_reach(&["staff-run", &ceo, &name, "--", &line]).map(|out| out.trim().to_string())
}

/// What a member's last run made, opened with the Mac's `open`: the file in the project's folder, or its copy here.
#[tauri::command]
async fn staff_made(ceo: String, name: String) -> Result<(), String> {
    let path = staff_reach(&["made", &ceo, &name])?;
    open::open_file(Path::new("/usr/bin/open"), path.trim_end_matches(|ch| ch == '\n' || ch == '\r'))
}

/// A visible agent of a trade opened beside the project's CEO on his line, by `ceo.py agent`: its last line printed.
#[tauri::command]
async fn staff_agent(ceo: String, trade: String, line: String) -> Result<String, String> {
    let out = staff_reach(&["agent", &ceo, "--trade", &trade, "--", &line])?;
    Ok(out.lines().rev().map(str::trim).find(|said| !said.is_empty()).unwrap_or_default().to_string())
}

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![feed, open_link, remove, tell, tell_thread, pin, staff, staff_run, staff_made, staff_agent])
        .run(tauri::generate_context!())
        .expect("the CEO app could not start");
}
