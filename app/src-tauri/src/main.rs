//! The CEO app: one window over the board's status files. Its command `feed` hands the page the board folder as it
//! is on disk, with the drawers left in the CEO home's `modules`, which the page's `model.js` reads; its command `thumb` adds the owner's thumb, a line the page built,
//! to `thumbs.jsonl` in the CEO home. That one file is all the app writes.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod drawers;
mod feed;
mod thumbs;

/// The board folder's status files and the drawers left in the CEO home's `modules`, as one JSON string, read off
/// the main thread.
#[tauri::command]
async fn feed() -> String {
    drawers::desk()
}

/// One thumb's line, as the page built it, added to the CEO home's `thumbs.jsonl`; its error is the page's to say.
#[tauri::command]
async fn thumb(line: String) -> Result<(), String> { thumbs::save(&feed::ceo_home(), &line) }

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![feed, thumb])
        .run(tauri::generate_context!())
        .expect("the CEO app could not start");
}
