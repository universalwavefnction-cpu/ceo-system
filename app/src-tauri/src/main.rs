//! The CEO app: one window over the board's status files. Its command `feed` hands the page the board folder as it
//! is on disk, with the drawers left in the CEO home's `modules`, which the page's `model.js` reads; its command `thumb` adds the owner's thumb, a line the page built,
//! to `thumbs.jsonl` in the CEO home. That one file is all the app writes. A sheet's button reaches the CEO's chat
//! (`chat.rs`): `chat_panes` reads which CEO chats herdr holds on this Mac, `chat_type` types the button's message on one
//! chat's input line and `chat_copy` hands it to the clipboard. The app types into a chat and never sends: no key is
//! pressed, the owner presses Enter there himself.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod chat;
mod drawers;
mod feed;
mod thumbs;

use std::path::Path;

/// The board folder's status files and the drawers left in the CEO home's `modules`, as one JSON string, read off
/// the main thread.
#[tauri::command]
async fn feed() -> String {
    drawers::desk()
}

/// One thumb's line, as the page built it, added to the CEO home's `thumbs.jsonl`; its error is the page's to say.
#[tauri::command]
async fn thumb(line: String) -> Result<(), String> { thumbs::save(&feed::ceo_home(), &line) }

/// The fleet file and each running CEO session's agents as herdr lists them, as one JSON string the page routes by.
#[tauri::command]
async fn chat_panes() -> String { chat::panes(&chat::herdr(), &feed::ceo_home()) }

/// text typed on the input line of the chat target in session, focused there; never sent. Its error is the page's to say.
#[tauri::command]
async fn chat_type(session: String, target: String, text: String) -> Result<(), String> {
    chat::type_in(&chat::herdr(), &session, &target, &text)
}

/// text on the clipboard, when no chat can be typed in.
#[tauri::command]
async fn chat_copy(text: String) -> Result<(), String> { chat::copy(Path::new("/usr/bin/pbcopy"), &text) }

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![feed, thumb, chat_panes, chat_type, chat_copy])
        .run(tauri::generate_context!())
        .expect("the CEO app could not start");
}
