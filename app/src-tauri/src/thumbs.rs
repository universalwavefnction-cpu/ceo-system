//! The owner's thumbs on what the desk showed: one JSON line a press, only ever added, in `thumbs.jsonl` of the
//! CEO home. The page builds the line (`model.js` `thumbLine`); this file only checks it is one object and adds it.
use std::fs;
use std::io::Write;
use std::path::Path;

/// Adds line and a line break to `home/thumbs.jsonl` in one write, making home and the file when missing; refuses a
/// line holding a line break, or one that is not `{…}`, so the file stays one object a line.
pub fn save(home: &Path, line: &str) -> Result<(), String> {
    if line.contains(['\n', '\r']) || !line.starts_with('{') || !line.ends_with('}') {
        return Err("a thumb is one JSON object on one line".into());
    }
    let path = home.join("thumbs.jsonl");
    fs::create_dir_all(home).map_err(|why| format!("{}: {why}", home.display()))?;
    let mut file = fs::OpenOptions::new().create(true).append(true).open(&path)
        .map_err(|why| format!("{}: {why}", path.display()))?;
    file.write_all(format!("{line}\n").as_bytes()).map_err(|why| format!("{}: {why}", path.display()))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn each_line_is_added_once_in_a_home_made_when_missing_and_a_bad_line_is_refused() {
        let home = std::env::temp_dir().join(format!("ceo-app-thumbs-{}", std::process::id())).join("home");
        let _ = fs::remove_dir_all(home.parent().unwrap());
        save(&home, r#"{"thumb":"up"}"#).unwrap();
        save(&home, r#"{"thumb":"down","note":"a\nb"}"#).unwrap();
        for bad in ["{\"a\":1}\n{}", "[1]", "", "{\r}"] {
            assert!(save(&home, bad).is_err(), "{bad:?} was kept");
        }
        let kept = fs::read_to_string(home.join("thumbs.jsonl")).unwrap();
        assert_eq!(kept, "{\"thumb\":\"up\"}\n{\"thumb\":\"down\",\"note\":\"a\\nb\"}\n");
        fs::write(home.parent().unwrap().join("plain"), "x").unwrap();
        assert!(save(&home.parent().unwrap().join("plain").join("home"), "{}").is_err());
        fs::remove_dir_all(home.parent().unwrap()).unwrap();
    }
}
