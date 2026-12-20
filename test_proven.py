"""`ceo.py proof` refuses what it cannot key and the maps read each proof line's state; unkeyed intents stay as today."""
import json
import subprocess
import unittest

import board
import ceo
import test_ceo
import test_tick

MONEY = ("# Money\n\n## Map\n### Book\n- plans/money.md — the book\n  - Bills are tracked #p1\n  - Reminders are sent #p2\n"
         "- The owner pays a bill from his phone #k1\n")
PLAIN = "# Plain\n\n## Map\n### Only\n- plans/plain.md — plain work\n  - Plain piece #p1\n"
OLD = "# Old\n\n## Map\n### Only\n- plans/old.md — old work\n  - Old piece\n"


def order(title, said=""):
    text = test_ceo.order_text("test -f built", title=title)
    return text.replace("\n## Goal", f"\n\nServes: {said}\n\n## Goal", 1) if said else text


class Proven(test_tick.TickCase):
    def file(self, files, message="filed"):
        for path, text in files.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def land(self, *slugs):  # each order merged by a commit on main made now
        self.git("commit", "-q", "--allow-empty", "-m", "landed " + " ".join(slugs))
        for slug in slugs:
            run = self.repo / ".ceo" / "runs" / slug
            run.mkdir(parents=True, exist_ok=True)
            (run / "result.json").write_text(json.dumps(dict(order=f"orders/{slug}.md", state="done",
                                                             merged=self.git("rev-parse", "HEAD"))))

    def entry(self, intent):
        done = self.ceo("board", "--name", "x", "--host", "here")
        self.assertEqual(done.returncode, 0, done.stderr)
        return next(one for one in json.loads(done.stdout)["maps"] if one["intent"] == intent)

    def proof(self, key, result, *how, intent="intents/money.md"):
        words = how[0].split() if len(how) == 1 and how[0] == " ".join(how[0].split()) and how[0] else list(how)
        return self.ceo("proof", intent, key, result, *words)

    def closed(self, intent):
        found = subprocess.run(["git", "show", f"main:{intent[:-3]}.closed"], cwd=self.repo, env=self.env, capture_output=True, text=True)
        return found.stdout if found.returncode == 0 else None

    def money(self):
        self.file({"intents/money.md": MONEY, "plans/money.md": "# Money\n- orders/001-bills-are-tracked.md\n- orders/002-reminders-are-sent.md\n",
                   "orders/001-bills-are-tracked.md": order("Bills are tracked", "intents/money.md #p1"),
                   "orders/002-reminders-are-sent.md": order("Reminders are sent", "intents/money.md #p2")})
        self.land("001-bills-are-tracked", "002-reminders-are-sent")

    def unkeyed(self, lines, *rows):  # OLD with more proof lines, its work merged, and these rows in .ceo/proof.jsonl
        self.file({"intents/old.md": OLD + lines, "plans/old.md": "# Old\n- orders/001-old-piece.md\n",
                   "orders/001-old-piece.md": order("Old piece", "on top")})
        self.land("001-old-piece")
        (self.repo / ".ceo" / "proof.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
        seen = self.entry("intents/old.md")
        self.assertEqual((seen["open"], seen.get("closed"), "phase" in seen), (False, "finished", False))
        return seen["stages"][0]

    def test_an_unkeyed_intent_matches_a_proof_line_ending_in_a_key_by_its_whole_words(self):
        record = dict(at="2026-12-09T10:00:00+00:00", stage="Only", department="Phone payment #k1", item="payment", proof="paid",
                      result="passed")
        stage = self.unkeyed("- Phone payment #k1\n", record)
        self.assertEqual((stage["departments"], stage["proof"], stage["proven"]),
                         (["Phone payment #k1"], [dict(line="Phone payment #k1", row=record, state="passed")], "passed"))

    def test_an_unkeyed_intent_keeps_a_trailing_key_in_its_words_and_no_record_of_the_words_without_it_counts(self):
        lines = "- Phone — pays from his phone #k1\n- Card payment #k2\n"
        self.assertEqual([[n[0], n[1], n[-1]] for _, named in ceo.stages(OLD + lines) for n in named][1:],
                         [["Phone", "pays from his phone #k1", ""], ["Card payment #k2", "", ""]])
        stage = self.unkeyed(lines, dict(at="2026-12-09T10:00:00+00:00", stage="Only", department="Card payment", item="card", proof="paid"),
                             dict(at="2026-12-09T10:00:00+00:00", stage="Only", department="Phone", item="phone", proof="tapped", result="failed"))
        self.assertEqual([(one["line"], one["state"]) for one in stage["proof"]], [("Phone", "failed"), ("Card payment #k2", "not yet run")])
        self.assertEqual(stage["proven"], "failed")
        tip = self.git("rev-parse", "main")
        self.assertEqual(self.ceo("proof", "intents/old.md", "#k2", "passed", "paid").returncode, 2, "ceo.py proof took an unkeyed intent")
        self.assertEqual(self.git("rev-parse", "main"), tip)

    def test_proof_refusals_duplicate_or_missing_keys_and_hand_and_mock_landings(self):
        tricky = ("# Tricky\n\n## Map\n### First\n- plans/t.md — work\n  - Hand piece #p1\n  - Mock piece #p2\n"
                  "- No key proof\n- Shared with piece #p1\n- Twin proof #dup\n- Twin again #dup\n"
                  "### Second\n- Valid proof — checked #k1\n")
        self.assertEqual([(n[0], n[-1]) for _, named in ceo.stages(tricky) for n in named],
                         [("plans/t.md", ""), ("No key proof", ""), ("Shared with piece", "p1"),
                          ("Twin proof", "dup"), ("Twin again", "dup"), ("Valid proof", "k1")])
        # Stage Second has no plan yet, so its state is ahead. Give Second a plan with a hand-landed piece.
        tricky += "- plans/t2.md — second\n  - Second hand #p3\n"
        self.file({"intents/tricky.md": tricky,
                   "intents/unkeyed.md": "# Unkeyed\n\n## Map\n### One\n- plans/u.md\n  - Plain\n- Only proof #k9\n",
                   "plans/t.md": "# T\n- orders/001-hand.md\n- orders/002-mock.md\n",
                   "plans/t2.md": "# T2\n- orders/003-hand2.md\n- orders/004-cut.md\n",
                   "orders/001-hand.md": order("Hand piece", "intents/tricky.md #p1"),
                   "orders/002-mock.md": order("Mock piece", "intents/tricky.md #p2"),
                   "orders/003-hand2.md": order("Second hand", "intents/tricky.md #p3"),
                   "orders/004-cut.md": order("Cut extra", "intents/tricky.md on top"),
                   "orders/004-cut.cut": "Cut.\n"})
        (self.repo / ".ceo" / "landed-by-hand").mkdir(parents=True)
        (self.repo / ".ceo" / "landed-by-hand" / "001-hand").write_text("")
        (self.repo / ".ceo" / "landed-by-hand" / "003-hand2").write_text("")
        (self.repo / ".ceo" / "runs" / "002-mock").mkdir(parents=True)
        (self.repo / ".ceo" / "runs" / "002-mock" / "result.json").write_text(
            json.dumps(dict(order="orders/002-mock.md", state="done", mocks=[{}], picked=1, branch="b")))
        (self.repo / ".ceo" / "proof.jsonl").write_text(json.dumps(
            dict(at="2026-12-09T10:00:00+00:00", stage="First", department="No key proof", item="i", proof="by wording")) + "\n")
        tip = self.git("rev-parse", "main")
        for intent, key, res, how in (
                ("intents/missing.md", "#k1", "passed", ("ok",)),
                ("intents/unkeyed.md", "#k9", "passed", ("ok",)),
                ("intents/tricky.md", "k1", "passed", ("ok",)),
                ("intents/tricky.md", "#p1", "passed", ("ok",)),
                ("intents/tricky.md", "#dup", "passed", ("ok",)),
                ("intents/tricky.md", "#k1", "passed", ()),
                ("intents/tricky.md", "#k1", "passed", ("   ",)),
                ("intents/tricky.md", "#k1", "passed", ("two\nlines",)),
                ("intents/tricky.md", "#k1", "passed", ("x" * 301,))):
            done = self.ceo("proof", intent, key, res, *how)
            self.assertEqual(done.returncode, 2, (intent, key, res, how, done.stdout, done.stderr))
        self.assertEqual(self.git("rev-parse", "main"), tip, "a refused proof command recorded on main")
        self.assertEqual(self.ceo("proof", "intents/tricky.md", "#k1", "passed", "é" * 300).returncode, 0)
        seen = self.entry("intents/tricky.md")
        self.assertEqual([(p["line"], p["state"]) for p in seen["stages"][0]["proof"]],
                         [("No key proof", "not yet run"), ("Shared with piece", "not yet run"),
                          ("Twin proof", "not yet run"), ("Twin again", "not yet run")])
        self.assertEqual(seen["stages"][1]["proof"][0]["state"], "passed")
        main, _, intents, home = ceo.open_intents(self.repo)
        self.assertIn("intents/tricky.md", board.unfinished(self.repo, main, home, intents))


if __name__ == "__main__":
    unittest.main()
