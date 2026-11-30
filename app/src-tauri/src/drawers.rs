//! The drawers other programs leave in the CEO home's `modules` folder, as they are on disk: each drawer folder's
//! `manifest.json` and `data.json`, read as `feed.rs` reads a status file. The standard library alone, like `feed.rs`,
//! so `rustc` compiles the two without Cargo or Tauri. Nothing is classified here: `model.js` decides what a drawer says.
use crate::feed;
use std::fs;
use std::io::ErrorKind;
use std::path::Path;

/// `{"dir": …, "drawers": [{"name", "manifest", "data"}, …]}`: one entry per folder of dir whose name does not start
/// with a dot, sorted by name, each file as `feed::file` gives it, or `null` where the name is a folder. A dir that
/// does not exist holds no drawer; one that cannot be read otherwise gives no drawers and an `"error"`.
pub fn drawers(dir: &Path) -> String {
    let mut out = format!("{{\"dir\":{},\"drawers\":[", feed::quote(&dir.to_string_lossy()));
    match fs::read_dir(dir) {
        Ok(entries) => {
            let mut names: Vec<_> = entries
                .filter_map(Result::ok)
                .filter(|entry| !entry.file_name().to_string_lossy().starts_with('.') && folder(entry))
                .map(|entry| entry.file_name())
                .collect();
            names.sort();
            let one = |folder: &Path, file: &str| feed::file(&folder.join(file)).unwrap_or_else(|| "null".to_string());
            let shown: Vec<String> = names.iter().map(|name| {
                let folder = dir.join(name);
                format!("{{\"name\":{},\"manifest\":{},\"data\":{}}}", feed::quote(&name.to_string_lossy()),
                        one(&folder, "manifest.json"), one(&folder, "data.json"))
            }).collect();
            out.push_str(&shown.join(","));
            out.push_str("]}");
        }
        Err(why) if why.kind() == ErrorKind::NotFound => out.push_str("]}"),
        Err(why) => out.push_str(&format!("],\"error\":{}}}", feed::quote(&format!("{} cannot be read: {}", dir.display(), why)))),
    }
    out
}

/// Whether an entry of the modules folder may be a drawer: a folder, or a link to one. The type comes from the listing
/// itself, so a folder that can be listed but not searched still shows its drawers, each unreadable; an entry whose type
/// cannot be told that way, or a link that cannot be followed for want of permission, is kept too, to show unreadable.
/// A link that leads nowhere, or round in a loop, is no folder.
fn folder(entry: &fs::DirEntry) -> bool {
    match entry.file_type() {
        Ok(kind) if kind.is_symlink() => match fs::metadata(entry.path()) {
            Ok(meta) => meta.is_dir(),
            Err(why) => why.kind() == ErrorKind::PermissionDenied,
        },
        Ok(kind) => kind.is_dir(),
        Err(_) => true,
    }
}

/// The desk's whole feed: the board's, as `feed::feed` gives it, with the drawers added as its last key.
pub fn desk() -> String {
    let board = feed::feed(&feed::board_dir());
    let open = board.strip_suffix('}').expect("feed::feed gives one JSON object");
    format!("{open},\"drawers\":{}}}", drawers(&feed::ceo_home().join("modules")))
}
