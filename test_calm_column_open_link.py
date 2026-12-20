"""The app's link opener (app/src-tauri/src/open.rs), built by rustc: a web link opens as the one argument of the program,
anything else is refused before a program runs, and the program's failure comes back as text."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_calm_column import ROOT, RUSTC


@unittest.skipUnless(RUSTC, "rustc is not installed, and open.rs is built by it alone")
class OpenLink(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = Path(tempfile.mkdtemp())
        harness = cls.work / "main.rs"
        harness.write_text(f"#[path = {json.dumps(str(ROOT / 'app' / 'src-tauri' / 'src' / 'open.rs'))}] mod open;\n"
                           "fn main() { let a: Vec<String> = std::env::args().collect();\n"
                           "  match open::open(std::path::Path::new(&a[1]), &a[2]) { Ok(()) => print!(\"opened\"),\n"
                           "    Err(why) => { print!(\"{why}\"); std::process::exit(3) } } }\n")
        built = subprocess.run([RUSTC, "--edition", "2021", "-o", str(cls.work / "opener"), str(harness)], capture_output=True, text=True, timeout=600)
        assert built.returncode == 0, built.stderr
        cls.stand_in = cls.work / "open"
        cls.stand_in.write_text('#!/bin/sh\nprintf "%s\\n" "$#" "$@" > "$RECORD"\n[ -z "$FAIL" ] || { echo "$FAIL" >&2; exit 4; }\n')
        cls.stand_in.chmod(0o755)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def open(self, url, fail=""):
        record = self.work / "record"
        record.unlink(missing_ok=True)
        done = subprocess.run([str(self.work / "opener"), str(self.stand_in), url], capture_output=True, text=True, timeout=60,
                              env={**os.environ, "RECORD": str(record), "FAIL": fail})
        return done.returncode, done.stdout, record.read_text() if record.exists() else None

    def test_a_web_link_opens_as_the_one_argument_and_anything_else_is_refused_before_a_program_runs(self):
        link = "https://h.example.test/try?a=1&b=$(id)"
        self.assertEqual(self.open(link), (0, "opened", f"1\n{link}\n"))
        self.assertEqual(self.open("http://h.test/" + "a" * 1986)[0], 0, "a link of 2,000 characters is refused")
        for bad in ("javascript:alert(1)", "file:///etc/passwd", "https://h.test/a b", "https://h.test/a\nb", "-a", "https://",
                    "https://h.test/\x07", "http://h.test/" + "a" * 1987):
            code, said, ran = self.open(bad)
            self.assertEqual((code, ran), (3, None), f"{bad[:40]!r} reached the program")
            self.assertIn("only a one-line http:// or https:// link", said)

    def test_the_programs_failure_comes_back_as_text(self):
        code, said, _ = self.open("https://h.test/", fail="no browser here")
        self.assertEqual(code, 3)
        self.assertIn("failed", said)
        self.assertIn("no browser here", said)
        self.assertIn("could not start", subprocess.run([str(self.work / "opener"), str(self.work / "none"), "https://h.test/"],
                                                        capture_output=True, text=True, timeout=60).stdout)


if __name__ == "__main__":
    unittest.main()
