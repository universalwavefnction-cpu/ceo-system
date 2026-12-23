//! The CEO app: one window over the board's status files. Its command `feed` hands the page the board folder as it is
//! on disk, which the page's `model.js` reads; `open_link` opens a need's one web link with the Mac's `open`
//! (`open.rs`); `remove` runs the kernel's `tools/reach.py drop` on the word the owner typed (`remove.rs`); `tell` sends his line to a CEO
//! and `tell_thread` reads its thread, through `reach.py tell` and `reach.py thread` (`tell.rs`); `pin` leaves his pin on a part
//! of the screen with that part's CEO, through `reach.py pin`, which runs its `ceo.py pin`; `staff` lists a project's staff and
//! `staff_run` runs one member on his line, through `reach.py staff` and `reach.py staff-run` (`tell::run`); `staff_made`
//! opens what a member made (`reach.py made`, then `open::open_file`), `staff_assign` adds one or brings it back and `staff_dismiss` lets
//! it go (`reach.py assign`, `reach.py dismiss`); `talk` reads the CEO's real conversation on this Mac (`reach.py talk`); `listen` and `hush`
//! start and end the microphone, whose words are made on this Mac (`listen.rs`). Only the kernel changes anything.
//! `piece` reads what an agent prepared and `press` answers it (`reach.py piece`, `reach.py press`).

mod feed;
mod listen;
mod open;
mod remove;
mod tell;

use std::path::Path;

/// The Mac's own Python, which runs every tool of the kernel.
const PYTHON: &str = "/usr/bin/python3";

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
    remove::remove(Path::new(PYTHON), &kernel.join("tools/reach.py"), &project, &intent, &word)
}

/// The owner's line to a project's CEO, opening a thread or in an open one: what it printed.
#[tauri::command]
async fn tell(ceo: String, thread: Option<String>, line: String) -> Result<String, String> {
    let mut args = vec!["tell", ceo.as_str()];
    args.extend(thread.as_deref().map(|id| ["--thread", id]).into_iter().flatten());
    args.extend(["--", line.as_str()]);
    bridge(&args)
}

/// A thread, as `ceo.py tell --show <id>` prints it: one JSON object.
#[tauri::command]
async fn tell_thread(ceo: String, id: String) -> Result<String, String> {
    bridge(&["thread", &ceo, &id])
}

/// The owner's pin on a part of the screen (its data-pin id), with the CEO of the part's project: what it printed, the
/// pin's number last.
#[tauri::command]
async fn pin(ceo: String, part: String, text: String) -> Result<String, String> {
    bridge(&["pin", &ceo, "--where", &part, "--", &text])
}

/// `tools/reach.py <args>` of the kernel's checkout, as `remove` finds it: its whole stdout, or its last stderr line.
fn bridge(args: &[&str]) -> Result<String, String> {
    let kernel = remove::kernel(std::env::var_os("CEO_KERNEL"), &feed::ceo_home())?;
    tell::run(Path::new(PYTHON), &kernel.join("tools/reach.py"), &feed::ceo_home(), args).map_err(|(how, last)| last.unwrap_or(how))
}

/// The real conversation of a project's CEO on this Mac, read only: a page, the one `before` a cursor, or what came `after`.
#[tauri::command]
async fn talk(project: String, before: Option<String>, after: Option<String>) -> Result<String, String> {
    let mut args = vec!["talk", project.as_str()];
    args.extend(before.as_deref().map(|at| ["--before", at]).into_iter().flatten());
    args.extend(after.as_deref().map(|at| ["--after", at]).into_iter().flatten());
    bridge(&args)
}

/// A project's staff, as `ceo.py staff --json` prints it: one JSON list.
#[tauri::command]
async fn staff(ceo: String) -> Result<String, String> { bridge(&["staff", &ceo]) }

/// The owner's line to one member of a project's staff, run to its end: the run's last line.
#[tauri::command]
async fn staff_run(ceo: String, name: String, line: String) -> Result<String, String> {
    bridge(&["staff-run", &ceo, &name, "--", &line]).map(|out| out.trim().to_string())
}

/// What a member's last run made, opened with the Mac's `open`: the file in the project's folder, or its copy here.
/// With a piece's key in the name's place: a copy here of the very bytes a yes to it acts on.
#[tauri::command]
async fn staff_made(ceo: String, name: String) -> Result<(), String> {
    let path = bridge(&["made", &ceo, &name])?;
    open::open_file(Path::new("/usr/bin/open"), path.trim_end_matches(|ch| ch == '\n' || ch == '\r'))
}

/// A piece an agent prepared, by its key, as it is now: one JSON object, with the text a yes acts on.
#[tauri::command]
async fn piece(ceo: String, key: String) -> Result<String, String> { bridge(&["piece", &ceo, &key]) }

/// His answer to that piece, yes, no or back with a line, signed on this Mac: what came of it, or why it was refused.
#[tauri::command]
async fn press(ceo: String, key: String, answer: String, line: Option<String>) -> Result<String, String> {
    bridge(&["press", &ceo, &key, &answer, "--", line.as_deref().unwrap_or_default()])
}

/// An agent added: its name, how often it works (none: when he calls it), what it is for; with no `trade`, the one let go under this name is back.
#[tauri::command]
async fn staff_assign(ceo: String, name: String, every: Option<String>, trade: Option<String>) -> Result<String, String> {
    let new = [every.as_deref().unwrap_or_default(), trade.as_deref().unwrap_or_default()];
    bridge(&[&["assign", ceo.as_str(), name.as_str()][..], if trade.is_some() { &new } else { &[] }].concat())
}

/// An agent let go; with no name, those let go before, as one JSON list.
#[tauri::command]
async fn staff_dismiss(ceo: String, name: Option<String>) -> Result<String, String> {
    bridge(&[&["dismiss", ceo.as_str()][..], name.as_deref().as_slice()].concat())
}

/// What he says from now on in `language` (en-US or ru-RU), each line of the helper to `heard`. Like `hush` it is not async: Tauri then
/// runs both on the main thread in the order he pressed, and only the turn is taken there.
#[tauri::command]
fn listen(language: String, heard: tauri::ipc::Channel<String>) {
    let (me, times) = (listen::next(), [30, 600, 3].map(std::time::Duration::from_secs));
    let helper = std::env::current_exe().map(|app| app.with_file_name("listen")).unwrap_or_default();
    std::thread::spawn(move || listen::listen(&helper, &["--locale", &language], times, me, |line| { let _ = heard.send(line.to_string()); }));
}

/// The microphone let go, whoever listens; its last words still come.
#[tauri::command]
fn hush() { listen::next(); }

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![feed, open_link, remove, tell, tell_thread, pin, staff, staff_run, staff_made, staff_assign, staff_dismiss, talk, listen, hush, piece, press])
        .run(tauri::generate_context!())
        .expect("the CEO app could not start");
}
