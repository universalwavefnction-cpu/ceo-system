"""`tools/week.py`: the kernel's Sunday report, on scratch repositories with a scratch origin, in a zone three hours ahead
of UTC all year; the model is a stand-in command and the tick's call is made at fixed local times."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

import ceo
from tools import week

SUNDAY, MAIN = date(2026, 11, 22), "refs/remotes/origin/main"
GIT = dict(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t.invalid",
           GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t.invalid", TZ="Etc/GMT-3")
ANSWER = {"groups": [{"name": "First", "notes": [2, 2, 7, "1", True]}, {"name": "Second", "notes": [2, 1]},
                     {"name": "Empty", "notes": [9]}], "changes": ["One.", "Two\nlines.", "x" * 400]}

def say(at, kind, slug, sentence):
    return json.dumps({"time": at, "event": kind, "slug": slug, "sentence": sentence})

class Week(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        patch = mock.patch.dict(os.environ, dict(GIT, CEO_HOME=str(self.tmp / "home")))
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(time.tzset)
        time.tzset()
        self.repo, origin = self.tmp / "kernel", self.tmp / "origin.git"
        self.git("init", "-q", "--bare", str(origin), cwd=self.tmp)
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        (self.repo / ".gitignore").write_text(".ceo/\n")
        (self.repo / "ceo.toml").write_text('disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\nnight = ""\ncleaner = ""\n')
        self.git("add", "-A")
        self.git("commit", "-qm", "the kernel")
        self.git("remote", "add", "origin", str(origin))
        self.git("push", "-q", "-u", "origin", "main")
        (self.repo / ".ceo" / "bells").mkdir(parents=True)
        (self.tmp / "home" / "board").mkdir(parents=True)
        self.children = {}

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.repo, check=True, capture_output=True, text=True).stdout

    def model(self, answer=ANSWER, code=0):
        """A stand-in model: it keeps its brief beside it, writes answer as WEEK.json and exits code."""
        script = self.tmp / f"model-{code}.py"
        script.write_text(f"import json, sys\nopen({str(self.tmp / 'brief')!r}, 'w').write(sys.stdin.read())\n"
                          f"json.dump({answer!r}, open('WEEK.json', 'w'))\nsys.exit({code})\n")
        return f"{sys.executable} -B {script}"

    def tick(self, at, model="true", own=None):
        """One call as the tick makes it at local time at; the children it started, each waited for."""
        self.git("fetch", "-q", "origin")
        before = dict(self.children)
        week.weekly(self.repo, MAIN, self.children, model, at=datetime.fromisoformat(at + "+03:00"), own=own or self.repo)
        new = [proc for key, proc in self.children.items() if before.get(key) is not proc]
        for proc in new:
            self.assertEqual(proc.wait(timeout=300), 0, (self.repo / ".ceo" / "tick.log").read_text()[-2000:])
        self.git("fetch", "-q", "origin")
        return len(new)

    def on_main(self, day):
        return subprocess.run(["git", "cat-file", "-e", f"{MAIN}:results/week-{day}.md"], cwd=self.repo,
                              stderr=subprocess.DEVNULL).returncode == 0

    def built(self, model, notes=("Why is it red?", "Which plan?")):
        """The report and message a build writes for SUNDAY's week, given thumbs-down notes."""
        (self.tmp / "home" / "thumbs.jsonl").write_text("".join(json.dumps(
            {"time": f"2026-11-1{6 + n}T09:00:00+00:00", "ceo": "kernel", "thumb": "down", "note": note}) + "\n"
            for n, note in enumerate(notes)))
        week.build(self.repo, SUNDAY, model, 60)
        folder = self.repo / ".ceo" / "week"
        return (folder / f"{SUNDAY}.md").read_text(), (folder / f"{SUNDAY}.txt").read_text()

    def test_another_folder_or_no_main_owes_none(self):
        self.assertEqual(self.tick("2026-11-22T10:00:00", own=self.tmp), 0)
        week.weekly(self.repo, None, self.children, "true", at=datetime.fromisoformat("2026-11-22T10:00:00+03:00"),
                    own=self.repo)
        self.assertEqual((self.children, (self.repo / ".ceo" / "week").exists()), ({}, False))
        self.assertEqual(self.tick("2026-11-22T10:00:00"), 1, "the kernel's own folder made none on a Sunday")

    def test_a_weekday_owes_one_only_after_the_report_of_the_sunday_before_is_on_main(self):
        self.assertEqual(self.tick("2026-11-18T12:00:00"), 0, "a weekday before any report made one")
        self.assertEqual(self.tick("2026-11-15T12:00:00"), 1)
        self.assertEqual((self.tick("2026-11-15T12:05:00"), self.on_main("2026-11-15")), (0, True))
        self.assertEqual(self.tick("2026-11-18T12:00:00"), 0, "the week of a report on main was made again")
        self.assertEqual(self.tick("2026-11-23T12:00:00"), 1, "a Monday after a missed Sunday made none")
        self.assertEqual((self.tick("2026-11-23T12:05:00"), self.on_main("2026-11-22")), (0, True))
        self.assertEqual(self.tick("2026-12-07T12:00:00"), 0, "an older Sunday was made")

    def test_a_build_starts_in_the_hours_9_to_20_alone(self):
        for at in ("2026-11-22T08:59:00", "2026-11-22T21:00:00", "2026-11-22T00:00:00"):
            self.assertEqual(self.tick(at), 0, f"a build started at {at}")
        self.assertFalse((self.repo / ".ceo" / "week").exists())
        self.assertEqual(self.tick("2026-11-22T09:00:00"), 1, "09:00 started none")
        (self.repo / ".ceo" / "week" / f"{SUNDAY}.txt").unlink()  # as though that build had failed
        self.assertEqual(self.tick("2026-11-22T20:59:00"), 1, "20:59 started none")

    def test_a_build_waits_an_hour_after_the_last_and_while_one_holds_the_lock(self):
        self.assertEqual(self.tick("2026-11-22T09:00:00"), 1)
        (self.repo / ".ceo" / "week" / f"{SUNDAY}.txt").unlink()  # as though that build had failed
        self.assertEqual(self.tick("2026-11-22T09:59:59"), 0, "a second build within the hour")
        lock = ceo.claim(self.repo / ".ceo" / "week.lock")
        self.assertEqual(self.tick("2026-11-22T10:00:00"), 0, "a build started while another held the lock")
        os.close(lock)
        self.assertEqual(self.tick("2026-11-22T10:00:00"), 1)

    def test_the_record_comes_on_the_next_pass_once_then_the_bell_with_its_short_line_and_its_message(self):
        self.assertEqual(self.tick("2026-11-22T09:00:00", self.model()), 1)
        self.assertFalse(self.on_main(SUNDAY), "the build recorded itself")
        bell = self.repo / ".ceo" / "bells" / f"week-{SUNDAY}.json"
        with mock.patch.object(week, "record_on_main", side_effect=ceo.Refused("origin is away")):
            self.assertEqual(self.tick("2026-11-22T09:05:00"), 0)
        self.assertFalse(bell.exists() or self.on_main(SUNDAY), "a refused record rang its bell")
        self.assertEqual(self.tick("2026-11-22T09:10:00"), 0)
        self.assertTrue(self.on_main(SUNDAY))
        count = self.git("rev-list", "--count", MAIN)
        message = (self.repo / ".ceo" / "week" / f"{SUNDAY}.txt").read_text()
        found = json.loads(bell.read_text())
        self.assertEqual({key: found[key] for key in ("key", "kind", "line", "message")}, {
            "key": f"week {SUNDAY}", "kind": "week", "message": message,
            "line": f"The week's report of Sunday {SUNDAY} is on main: results/week-{SUNDAY}.md"})
        self.assertTrue(message.startswith("The week of 15 November to 21 November: ") and len(found["line"]) <= 160)
        self.assertTrue(message.endswith(f"\nThe whole report: results/week-{SUNDAY}.md"), message)
        bell.unlink()  # a lost bell is written again; the report on main is not made twice
        self.assertEqual((self.tick("2026-11-22T09:15:00"), self.git("rev-list", "--count", MAIN)), (0, count))
        self.assertTrue(bell.exists())

    def test_the_model_groups_each_note_once_and_code_keeps_three_changes_of_one_line_each(self):
        report, message = self.built(self.model())
        self.assertIn("### First (1)\n\n2. kernel, 2026-11-17 12:00: \"Which plan?\"\n\n### Second (1)\n\n"
                      "1. kernel, 2026-11-16 12:00: \"Why is it red?\"\n\n## Three changes\n\n", report)
        self.assertNotIn("Empty", report)
        changes = report.split("## Three changes\n\n")[1].splitlines()
        self.assertEqual(changes[:2], ["1. One.", "2. Two lines."])
        self.assertTrue(changes[2].startswith("3. xxx") and len(changes[2]) == 3 + 300 and changes[2].endswith("…"))
        self.assertIn("\n".join(changes) + "\nThe whole report:", message)
        brief = (self.tmp / "brief").read_text()
        self.assertTrue(brief.startswith((Path(ceo.__file__).parent / "routines" / "week.md").read_text()), brief[:200])
        self.assertTrue(brief.endswith('## The thumbs-down notes\n\n1. kernel, 2026-11-16 12:00: "Why is it red?"\n'
                                       '2. kernel, 2026-11-17 12:00: "Which plan?"\n'), brief[-300:])

    def test_a_failed_model_or_an_answer_without_three_changes_still_makes_the_report_its_notes_ungrouped(self):
        for model, why in ((self.model(code=3), "the model failed (3)"),
                           (self.model(dict(ANSWER, changes=["One.", " ", "Three."])),
                            "the model's answer did not hold exactly three changes"),
                           (self.model(dict(ANSWER, changes=["One.", "Two."])),
                            "the model's answer did not hold exactly three changes"), (None, ceo.NO_WORKER)):
            report, message = self.built(model)
            missing = f"The three changes are missing: {why}."
            self.assertTrue(report.endswith(f"## Three changes\n\n{missing}\n"), report[-200:])
            self.assertIn("### Not grouped (2)\n\n1. kernel", report)
            self.assertIn(f"\n{missing}\nThe whole report:", message)
        report, message = self.built(self.model(dict(ANSWER, changes=["Show the board.", "Two.", "Three."])))
        why = "the model's changes used the machinery's words, not the owner's"
        self.assertTrue(report.endswith(f"## Three changes\n\nThe three changes are missing: {why}.\n"), report[-200:])
        self.assertNotIn("board", (report + message).lower())
        for answer in (dict(ANSWER, changes=["This needs\tattention.", "Two.", "Three."]),  # judged as published
                       dict(ANSWER, changes=["x" * 293 + " boardwalk.", "Two.", "Three."])):
            report, message = self.built(self.model(answer))
            self.assertIn(why, report)
            self.assertNotRegex(report + message, r"(?i)\b(needs? attention|board)\b")
        report, _ = self.built(self.model(dict(ANSWER, groups=[{"name": "Needs\nattention", "notes": [1]}])))
        self.assertNotRegex(report, r"(?i)needs?\s+attention")
        groups = [{"name": "Bad notes", "notes": 1}, {"name": "The board hides it", "notes": [1]}, {"name": "Ok", "notes": [2]}]
        report, _ = self.built(self.model(dict(ANSWER, groups=groups)))  # a group never breaks the report
        self.assertIn("### Ok (1)\n\n2. kernel", report)
        self.assertIn("### Not grouped (1)\n\n1. kernel", report)
        self.assertNotIn("board", report.lower())
        report, _ = self.built(self.model(), notes=("  ",))
        self.assertIn("## The thumbs-down notes\n\nNo thumbs-down note this week.\n", report)

    def test_each_waste_is_counted_from_its_writers_words_and_none_outside_the_week(self):
        writers = {"a fresh reviewer found 2 problems in it": "a reviewer found problems",
                   "at the door, its done-when block exited 1": "it failed at the merge",
                   "the door cannot merge it: ./gate.sh exited 1": "it could not be merged",
                   "its review is blocked: no readable answer": "its review was blocked",
                   "blocked: the worker ended with an api error": "its run or its test failed"}
        lines = [say("2026-11-1%dT08:00:00+00:00" % (5 + n), "blocked" if "blocked" in words or "cannot" in words
                     else "failed", f"30{n}-x", f"X: {words}.") for n, words in enumerate(writers)]
        lines += [say("2026-11-14T20:59:59+00:00", "failed", "309-early", "X: its test does not pass."),
                  say("2026-11-21T21:00:00+00:00", "cut", "310-late", "X: cut; no more work goes into it.")]
        (self.repo / ".ceo" / "events.jsonl").write_text("\n".join(lines) + "\n")
        for n, why in enumerate(("below the RAM floor: 2 GB free", "the claude quota is at 3 %, under its floor of 5 %",
                                 "the login of claude failed", "a run before it left its branch")):
            (self.repo / ".ceo" / "bells" / f"unstarted-{n}.json").write_text(json.dumps({
                "kind": "unstarted", "line": f"`x` is eligible and not started: {why}", "time": f"2026-11-16T09:0{n}:00Z"}))
        numbers = week.measure(self.repo, SUNDAY)[0].splitlines()
        stopped = next(line for line in numbers if line.startswith("- Orders stopped by a failure: "))
        self.assertEqual(stopped, "- Orders stopped by a failure: 5: " + ", ".join(f"{kind} 1" for kind in writers.values())
                         + ".")
        self.assertIn("- Orders cut: 0.", numbers)
        self.assertIn("- Orders that waited unstarted until they were held: 4: memory 1, quota 1, login 1, another reason 1.",
                      numbers)
        self.assertIn("| Thumbs-up share, the desk's score | not measured this week: no thumb was pressed |", numbers)

if __name__ == "__main__":
    unittest.main()
