"""What keeps a project's book empty or partial is listed under `book.missing` through `ceo.py board` in fixed order
(unkeyed Map step lines, open orders missing a step or `finishes`/`part`, no standing sentence) and placed under
STATUS.md's Held section once a UTC day by the real tick with no wake of its own, clearing once the list empties."""
import json
import os
import shlex
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from test_ceo import hand, order_text
from test_tick import TickCase

KERNEL = Path(__file__).resolve().parent
LIVE = "# Live\n\n## Map\n### Now\n- plans/live.md — the work\n  - First step #a\n  - Second step #b\n- Proof line without a key\n"
PLAIN = "# Plain\n\n## Map\n### Now\n- plans/plain.md — unkeyed work\n  - First step\n  - Second step\n- Proof line without a key\n"
MIXED = "# Mixed\n\n## Map\n### Now\n- plans/mixed.md — partly keyed work\n  - Keyed step #p1\n  - Unkeyed step\n"
SHUT = "# Shut\n\n## Map\n### Past\n- plans/shut.md — closed work\n  - Old step one\n  - Old step two\n"
SHUT_KEYED = "# Shut\n\n## Map\n### Past\n- plans/shut.md — closed work\n  - Old step #a\n"
NO_SENTENCE = "No sentence stands for the book yet: ceo.py say"


def order(title, head=""):
    return order_text("test -f built", title=title).replace("\n## Goal", f"\n{head}\n\n## Goal" if head else "\n## Goal", 1)


class Missing(TickCase):
    def setUp(self):
        super().setUp()
        self.env["PYTHONDONTWRITEBYTECODE"] = "1"

    def file(self, files, message="filed"):
        for path, text in files.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def mark_merged(self, *slugs):
        tip = self.git("rev-parse", "HEAD")
        for slug in slugs:
            self.run_dir(slug).mkdir(parents=True, exist_ok=True)
            (self.run_dir(slug) / "result.json").write_text(json.dumps({"order": f"orders/{slug}.md", "state": "done", "merged": tip}))

    def mark_reviewed(self, *slugs):
        tip = self.git("rev-parse", "HEAD")
        for slug in slugs:
            run = self.run_dir(slug)
            run.mkdir(parents=True, exist_ok=True)
            (run / "result.json").write_text(json.dumps({"order": f"orders/{slug}.md", "head": tip, "state": "done"}))
            (run / "review.json").write_text(json.dumps({"verdict": "survives", "commit": tip}))

    def board(self):
        done = self.ceo("board", "--name", "repo", "--host", "vps")
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def held_lines(self):
        text = (self.repo / "STATUS.md").read_text(encoding="utf-8") if (self.repo / "STATUS.md").exists() else ""
        return text.split("## Held\n", 1)[1].split("\n## ", 1)[0].splitlines() if "## Held\n" in text else []

    def test_a_map_without_keys_is_said(self):
        self.file({"intents/plain.md": PLAIN, "intents/mixed.md": MIXED, "intents/shut.md": SHUT,
                   "intents/shut.closed": "Closed by hand.\n"})
        said = self.ceo("say", "Two open intents still need step keys.")
        self.assertEqual(said.returncode, 0, said.stderr)
        self.assertEqual(self.board()["book"]["missing"], [
            "`intents/mixed.md` has 1 step line with no `#<key>` under `## Map`",
            "`intents/plain.md` has 2 step lines with no `#<key>` under `## Map`",
        ])

    def test_an_open_order_without_its_word_is_said(self):
        round2 = ("# Third: round 2\n\nORDER: 003\nROUND: 2\nREPLACES: orders/003-root.md\n\n"
                  + order_text("test -f built", title="")[1:])
        self.file({
            "intents/live.md": LIVE,
            "intents/shut.md": SHUT_KEYED,
            "intents/shut.closed": "Closed by hand.\n",
            "plans/live.md": "# Live\n- orders/001-no-serves.md\n- orders/002-no-word.md\n- orders/004-merged.md\n",
            "plans/shut.md": "# Shut\n- orders/006-shut-plan.md\n",
            "orders/001-no-serves.md": order("First"),
            "orders/002-no-word.md": order("Second", "Serves: intents/live.md #a"),
            "orders/003-root.md": order("Third", "Serves: intents/live.md #b"),
            "orders/003-round-2.md": round2,
            "orders/004-merged.md": order("Merged"),
            "orders/005-cut.md": order("Cut", "Serves: intents/live.md #a"),
            "orders/005-cut.cut": "Dropped.\n",
            "orders/006-shut-plan.md": order("Shut plan"),
            "orders/007-shut-serves.md": order("Shut serves", "Serves: intents/shut.md #a"),
            "orders/008-top.md": order("Top", "Serves: on top"),
            "orders/009-bug-4-fix.md": order("Bug four"),
        })
        self.mark_merged("004-merged")
        self.assertEqual(self.ceo("say", "Three open orders still need book lines or words.").returncode, 0)
        got = self.board()["book"]["missing"]
        self.assertEqual(got, [
            "`orders/001-no-serves.md`: it names no intent line: neither it nor the order it continues holds a `Serves:` line",
            "`orders/002-no-word.md` serves `#a` of `intents/live.md` and says neither `finishes` nor `part`: ceo.py serves --declare orders/002-no-word.md=finishes|part",
            "`orders/003-round-2.md` serves `#b` of `intents/live.md` and says neither `finishes` nor `part`: ceo.py serves --declare orders/003-round-2.md=finishes|part",
        ])
        self.assertEqual(self.ceo("serves", "--declare", "orders/002-no-word.md=finishes").returncode, 0)
        self.assertEqual(self.ceo("serves", "--declare", "orders/003-round-2.md=part").returncode, 0)
        self.assertEqual(self.board()["book"]["missing"], [got[0]])

    def test_a_cut_replacement_reports_the_uncut_reviewed_round(self):
        self.file({
            "intents/live.md": LIVE,
            "plans/live.md": "# Live\n- orders/001-root.md\n",
            "orders/001-root.md": order("Root", "Serves: intents/live.md #a"),
            "orders/001-round-2.md": order("Round two", "ORDER: 001\nROUND: 2\nREPLACES: orders/001-root.md"),
            "orders/001-round-2.cut": "Cut round two.\n",
        })
        self.mark_reviewed("001-root")
        self.assertEqual(self.ceo("say", "The first step is awaiting merge.").returncode, 0)
        self.assertEqual(self.board()["book"]["missing"], [
            "`orders/001-root.md` serves `#a` of `intents/live.md` and says neither `finishes` nor `part`: "
            "ceo.py serves --declare orders/001-root.md=finishes|part",
        ])
        self.assertEqual(self.ceo("serves", "--declare", "orders/001-root.md=finishes").returncode, 0)
        self.assertEqual(self.board()["book"]["missing"], [])

    def test_cut_latest_round_reports_only_uncut_mergeable_rounds(self):
        no_line = "it names no intent line: neither it nor the order it continues holds a `Serves:` line"
        self.file({
            "intents/live.md": LIVE,
            "plans/live.md": (
                "# Live\n- orders/001-root.md\n- orders/002-root.md\n"
                "- orders/004-alpha.md\n- orders/005-root.md\n- orders/006-root.md\n"
            ),
            "orders/001-root.md": order("One root", "Serves: intents/live.md #a"),
            "orders/001-root.cut": "Cut root even though reviewed.\n",
            "orders/001-round-2.md": order("One round 2", "ORDER: 001\nROUND: 2\nREPLACES: orders/001-root.md"),
            "orders/001-round-3.md": order("One round 3", "ORDER: 001\nROUND: 3\nREPLACES: orders/001-round-2.md"),
            "orders/001-round-3.cut": "Cut round 3.\n",
            "orders/002-root.md": order("Two root"),
            "orders/003-round-2.md": order("Three replaces two", "ORDER: 003\nROUND: 2\nREPLACES: orders/002-root.md"),
            "orders/003-round-2.cut": "Cut cross-number replacement.\n",
            "orders/004-alpha.md": order("Four alpha"),
            "orders/004-beta.md": order("Four beta", "Serves: intents/live.md #b finishes"),
            "orders/004-gamma.md": order("Four gamma", "ORDER: 004\nROUND: 2\nREPLACES: orders/004-beta.md"),
            "orders/004-gamma.cut": "Cut gamma while alpha and beta stay reviewed.\n",
            "orders/005-root.md": order("Five unreviewed"),
            "orders/005-round-2.md": order("Five round 2", "ORDER: 005\nROUND: 2\nREPLACES: orders/005-root.md"),
            "orders/005-round-2.cut": "Cut finishes family with no reviewed round.\n",
            "orders/006-root.md": order("Six root", "Serves: intents/live.md #a"),
            "orders/006-round-2.md": order("Six unreviewed", "ORDER: 006\nROUND: 2\nREPLACES: orders/006-root.md"),
            "orders/006-round-3.md": order("Six round 3", "ORDER: 006\nROUND: 3\nREPLACES: orders/006-round-2.md"),
            "orders/006-round-3.cut": "Cut round 3 while only round 1 is reviewed.\n",
        })
        self.mark_reviewed("001-root", "001-round-2", "002-root", "004-alpha", "004-beta", "006-root")
        self.assertEqual(self.ceo("say", "Reviewed rounds remain mergeable under cut replacements.").returncode, 0)
        self.assertEqual(self.board()["book"]["missing"], [
            "`orders/001-round-2.md` serves `#a` of `intents/live.md` and says neither `finishes` nor `part`: "
            "ceo.py serves --declare orders/001-round-2.md=finishes|part",
            f"`orders/002-root.md`: {no_line}",
            f"`orders/004-alpha.md`: {no_line}",
            "`orders/006-root.md` serves `#a` of `intents/live.md` and says neither `finishes` nor `part`: "
            "ceo.py serves --declare orders/006-root.md=finishes|part",
        ])
        self.file({"orders/001-round-2.cut": "Cut last reviewed round of family one.\n"}, "cut round 2")
        self.assertFalse(any("orders/001-" in line for line in self.board()["book"]["missing"]))

    def test_no_sentence_is_said(self):
        self.file({
            "intents/live.md": LIVE,
            "plans/live.md": "# Live\n- orders/001-a.md\n",
            "orders/001-a.md": order("First", "Serves: intents/live.md #a finishes"),
        })
        self.assertEqual(self.ceo(*hand(self, "Check the first step once built")).returncode, 0)
        self.assertEqual(self.board()["book"]["missing"], [NO_SENTENCE])
        self.assertTrue(NO_SENTENCE.endswith("ceo.py say"))
        self.assertEqual(self.ceo("say", "The first step is queued; the second awaits an order.").returncode, 0)
        self.assertEqual(self.board()["book"]["missing"], [])

    def test_a_full_book_has_nothing_missing(self):
        self.file({
            "intents/shut.md": SHUT,
            "intents/shut.closed": "Closed by hand.\n",
            "plans/shut.md": "# Shut\n- orders/001-shut.md\n",
            "orders/001-shut.md": order("Shut"),
        })
        self.assertEqual(self.board()["book"]["missing"], [])
        self.file({
            "intents/live.md": LIVE,
            "plans/live.md": "# Live\n- orders/002-live.md\n- orders/003-merged.md\n- orders/004-cut.md\n",
            "orders/002-live.md": order("Live", "Serves: intents/live.md #a finishes"),
            "orders/003-merged.md": order("Merged"),
            "orders/004-cut.md": order("Cut", "Serves: intents/live.md #b"),
            "orders/004-cut.cut": "Cut.\n",
        })
        self.mark_merged("003-merged")
        self.assertEqual(self.ceo("say", "The first step is queued.").returncode, 0)
        status = self.board()
        self.assertEqual(status["book"]["missing"], [])
        self.assertEqual(list(status)[-1], "book")
        self.assertEqual(list(status["book"])[-1], "unbooked")
        self.assertEqual(set(status["book"]),
                         {"percent", "built", "total", "says", "age", "needs", "intents", "fixes", "missing", "checked_at", "verdict", "pins", "unbooked"})

    def test_the_daily_listing_tells_the_ceo_once_a_day(self):
        clock = self.tmp / "clock"
        clock.mkdir()
        (clock / "sitecustomize.py").write_text(
            "import os\nif at := os.environ.get('FAKE_NOW'):\n"
            "    import ceo_base\n    ceo_base.now = lambda timespec='seconds': at\n",
            encoding="utf-8",
        )
        prior = self.env.get("PYTHONPATH")
        self.env["PYTHONPATH"] = os.pathsep.join(filter(None, (str(clock), str(KERNEL), prior)))
        calls = self.tmp / "ceo-calls.log"
        ceo_stub = self.tmp / "fake-ceo.py"
        ceo_stub.write_text(f"import sys\nopen({str(calls)!r}, 'a').write('called\\n')\n", encoding="utf-8")
        toml = (self.repo / "ceo.toml").read_text(encoding="utf-8") + f"ceo = {json.dumps(shlex.join([sys.executable, str(ceo_stub)]))}\n"

        base = (datetime.now(timezone.utc) + timedelta(days=1)).replace(minute=0, second=0, microsecond=0)
        day = lambda offset, hour=9: (base + timedelta(days=offset)).replace(hour=hour).isoformat()

        def tick_at(when):
            self.env["FAKE_NOW"] = when
            self.idle_tick()
            return self.held_lines()

        self.file({"ceo.toml": toml, "intents/plain.md": LIVE}, "start full")
        self.assertEqual(self.ceo("say", "Both steps are ready to file.").returncode, 0)
        self.assertEqual(self.board()["book"]["missing"], [])
        self.assertEqual(tick_at(day(0)), [], "an empty missing list added a Held line")

        self.file({
            "intents/plain.md": PLAIN,
            "plans/plain.md": "# Plain\n- orders/001-first.md\n",
            "orders/001-first.md": order("First"),
            "book.jsonl": "",
        }, "unkeyed project")
        expected = self.board()["book"]["missing"]
        self.assertEqual([line.startswith(prefix) for line, prefix in zip(expected, (
            "`intents/plain.md` has 2 step lines", "`orders/001-first.md`:", "No sentence stands"))], [True, True, True])
        want = [f"- {line}" for line in expected]
        day1 = tick_at(day(1, 9))
        self.assertEqual([line for line in day1 if line in want], want, f"missing lines not listed in order:\n{day1}")

        status_path = self.repo / "STATUS.md"
        status_path.write_text(status_path.read_text(encoding="utf-8").replace(want[0] + "\n", ""), encoding="utf-8")
        self.file({"intents/extra.md": MIXED}, "second unkeyed intent same day")
        same_day = tick_at(day(1, 18))
        self.assertNotIn(want[0], same_day, "the daily listing ran twice in one UTC day")
        self.assertFalse(any("intents/extra.md" in line for line in same_day), "a new missing line appeared twice in one UTC day")

        want_day2 = [f"- {line}" for line in self.board()["book"]["missing"]]
        day2 = tick_at(day(2, 9))
        for line in want_day2:
            self.assertEqual(day2.count(line), 1, f"expected once on day 2: {line}\n{day2}")

        self.file({
            "intents/plain.md": LIVE.replace("plans/live.md", "plans/plain.md"),
            "intents/extra.closed": "Closed by hand.\n",
            "orders/001-first.md": order("First", "Serves: intents/plain.md #a finishes"),
        }, "mend book")
        self.assertEqual(self.ceo("say", "The first step is queued.").returncode, 0)
        self.assertEqual(self.board()["book"]["missing"], [])
        for when in (day(3, 9), day(4, 9)):
            held = tick_at(when)
            self.assertEqual([line for line in held if line in want_day2], [], f"cleared lines lingered on {when}:\n{held}")
        self.assertFalse(calls.exists(), "the daily listing woke the CEO command")


if __name__ == "__main__":
    unittest.main()
