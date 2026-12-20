"""What a staff member's run and record read as, with no project around them: the result line and artifact its output
names, and its due time and grace from its record (the tick's rule 1)."""
import json
import shutil
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import ceo_staff

KERNEL = Path(__file__).resolve().parent

class Result(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.repo, ignore_errors=True)
        (self.repo / "out").mkdir()
        (self.repo / "out" / "note.md").write_text("a note\n")

    def of(self, text):
        return ceo_staff.result_of(text.encode() if isinstance(text, str) else text, self.repo)

    def test_a_stream_json_result_is_read_from_its_result_line(self):
        raw = json.dumps({"type": "result", "subtype": "success", "result": "Posted.\nartifact: out/note.md\n"})
        self.assertEqual(self.of(f'{{"type": "system"}}\nnoise\n{raw}\n'), ("Posted.", "out/note.md"))

    def test_plain_text_gives_its_last_line_that_is_neither_blank_nor_an_artifact(self):
        self.assertEqual(self.of("first\n  last one  \n\n   \nartifact: out/note.md\n"), ("last one", "out/note.md"))
        self.assertEqual(self.of(""), ("", None))
        self.assertEqual(self.of("artifact: out/note.md\n"), ("", "out/note.md"))
        self.assertEqual(self.of(b"bad \xff byte\n"), ("bad � byte", None))

    def test_control_characters_become_spaces_and_the_line_is_cut_at_300(self):
        self.assertEqual(self.of("a\x07b\tc\x1b[0m\n")[0], "a b c [0m")
        self.assertEqual(self.of("\x07" + "y" * 400 + "\n")[0], "y" * 300)

    def test_the_artifact_is_the_last_one_and_only_a_regular_file_inside_the_project(self):
        (self.repo / "out" / "dir").mkdir()
        outside = self.repo.parent / f"{self.repo.name}-outside.md"
        outside.write_text("x")
        self.addCleanup(outside.unlink)
        (self.repo / "out" / "link.md").symlink_to(outside)
        self.assertEqual(self.of("artifact: out/note.md\nartifact: nowhere.md\ndone\n"), ("done", None))
        self.assertEqual(self.of("artifact: nowhere.md\nartifact: out/note.md\ndone\n"), ("done", "out/note.md"))
        for path in (str(self.repo / "out" / "note.md"), "out/dir", f"../{outside.name}", "out/link.md", "a\0b"):
            self.assertEqual(self.of(f"artifact: {path}\ndone\n"), ("done", None), path)
        self.assertEqual(self.of("artifact:  out/note.md \ndone\n"), ("done", None))  # `artifact: (\S.*)`, once stripped

    def test_an_artifact_that_fails_to_resolve_is_none_and_the_result_stays(self):
        (self.repo / "out" / "a.md").symlink_to("b.md")
        (self.repo / "out" / "b.md").symlink_to("a.md")
        (self.repo / "out" / "self").symlink_to("self")
        for path in ("out/a.md", "out/self/note.md", "out/" + "n" * 5000, "out/" + "d/" * 3000 + "x"):
            self.assertEqual(self.of(f"done\nartifact: {path}\n"), ("done", None), path[:20])

    def test_a_dot_dot_after_a_missing_folder_or_a_file_fails_as_the_system_resolves_it(self):
        (self.repo / "out" / "latest.md").symlink_to("staging/../note.md")
        (self.repo / "out" / "up.md").symlink_to("note.md/../note.md")
        for path in ("out/latest.md", "out/up.md", "out/gone/../note.md", "out/note.md/../note.md", "gone/../out/note.md"):
            self.assertEqual(self.of(f"done\nartifact: {path}\n"), ("done", None), path)
        (self.repo / "out" / "staging").mkdir()
        self.assertEqual(self.of("done\nartifact: out/latest.md\n"), ("done", "out/latest.md"))
        self.assertEqual(self.of("done\nartifact: out/staging/../note.md\n"), ("done", "out/staging/../note.md"))


def local(*args):
    """A local wall-clock time, in seconds since the epoch: mid-July, away from any change of clocks."""
    return datetime(2026, 7, 15, *args).timestamp()


class Cadence(unittest.TestCase):
    """Rule 1, row by row: a member's due time and grace from its record."""
    def due(self, every, record, at=local(12, 0), refused=None):
        return ceo_staff.cadence({} if every is None else {"every": every}, refused, record, at)

    def iso(self, moment):
        return datetime.fromtimestamp(moment, timezone.utc).isoformat()

    def test_a_refused_member_or_one_with_no_every_has_no_due_time(self):
        self.assertIsNone(self.due("2h", {}, refused="its trade is not one line"))
        self.assertIsNone(self.due(None, {"start": self.iso(local(9, 0))}))

    def test_an_interval_counts_from_its_start(self):
        start = local(9, 0)
        for every, step in (("30m", 1800), ("2h", 7200), ("1d", 86400), ("9999m", 9999 * 60)):
            self.assertEqual(self.due(every, {"start": self.iso(start), "seen": self.iso(local(1, 0))}),
                             (start + step, step), every)

    def test_an_interval_with_no_start_is_due_from_its_seen_else_at_once(self):
        self.assertEqual(self.due("2h", {"seen": self.iso(local(10, 0))}), (local(10, 0), 7200))
        self.assertEqual(self.due("2h", {}), (local(12, 0), 7200))
        self.assertEqual(self.due("2h", {"start": "not a time", "seen": 7}), (local(12, 0), 7200))
        self.assertEqual(self.due("2h", {"start": "2026-07-15T09:00:00"}), (local(12, 0), 7200))  # no offset: none

    def test_a_daily_time_is_the_first_strictly_after_its_start_else_its_seen_else_at(self):
        self.assertEqual(self.due("09:30", {"start": self.iso(local(8, 0)), "seen": self.iso(local(1))}),
                         (local(9, 30), 3600))
        self.assertEqual(self.due("09:30", {"start": self.iso(local(9, 30))}), (local(9, 30) + 86400, 3600))
        self.assertEqual(self.due("09:30", {"seen": self.iso(local(10, 0))}), (local(9, 30) + 86400, 3600))
        self.assertEqual(self.due("13:05", {}), (local(13, 5), 3600))
        self.assertEqual(self.due("11:59", {}), (local(11, 59) + 86400, 3600))

    def test_a_daily_time_across_midnight(self):
        self.assertEqual(self.due("00:15", {"start": self.iso(local(23, 30))}), (local(0, 15) + 86400, 3600))
        self.assertEqual(self.due("23:45", {"start": self.iso(local(23, 30))}), (local(23, 45), 3600))
        self.assertEqual(self.due("00:00", {"start": self.iso(local(23, 59))}), (local(0, 0) + 86400, 3600))


class Size(unittest.TestCase):
    def test_each_file_of_the_staff_fits_the_gates_cap(self):
        """gate.sh's rule: a test file oversize.txt lists stays within its bytes there, every other file 32,000."""
        rows = (line.split() for line in (KERNEL / "oversize.txt").read_text().splitlines())
        caps = {row[0]: int(row[1]) for row in rows if len(row) > 1 and row[0].startswith("test_") and row[1].isdecimal()}
        files = sorted(KERNEL.glob("*_staff*.py"))
        self.assertIn(KERNEL / "test_staff.py", files)
        for path in files:
            self.assertLessEqual(path.stat().st_size, caps.get(path.name, 32000), path.name)


if __name__ == "__main__":
    unittest.main()
