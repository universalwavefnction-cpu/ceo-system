"""A built intent closes itself once its CEO used it and handed it over in one try, and a quiet one is put to its CEO once."""
import json
import os
import subprocess
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import book
import ceo
import ceo_tick
import ceo_trial
from test_ceo import USED, hand, order_text
from test_tick import TickCase

MONEY = ("# Money\n\n## Map\n### Book\n- plans/money.md — the book\n  - Bills are tracked #p1\n  - Reminders are sent #p2\n"
         "  - ~~A ledger export~~ #p3\n- The owner pays a bill from his phone #q1\n- A week of bills reads right #q2\n")
QUIET = "# Quiet\n\n## Map\n### Now\n- plans/quiet.md — quiet work\n  - A quiet step #p1\n"
LINE = "- `intents/quiet.md` has had nothing filed, cut or merged for 14 days: close it, or file what comes next"


def order(title, said):
    return order_text("test -f built", title=title).replace("\n## Goal", f"\n\nServes: {said}\n\n## Goal", 1)


class Close(TickCase):
    def file(self, files, message="filed", days=0):  # committed days ago
        for path, text in files.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text)
        self.git("add", "-A")
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S+0000", time.gmtime(time.time() - days * 86400))
        subprocess.run(["git", "commit", "-qm", message], cwd=self.repo, check=True, capture_output=True,
                       env={**self.env, "GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp})

    def land(self, *slugs):  # each order merged by a commit on main made now
        self.git("commit", "-q", "--allow-empty", "-m", "landed " + " ".join(slugs))
        for slug in slugs:
            self.run_dir(slug).mkdir(parents=True, exist_ok=True)
            (self.run_dir(slug) / "result.json").write_text(json.dumps(dict(order=f"orders/{slug}.md", state="done",
                                                                            merged=self.git("rev-parse", "HEAD"))))

    def show(self, path):
        done = subprocess.run(["git", "show", f"main:{path}"], cwd=self.repo, env=self.env, capture_output=True, text=True)
        return done.stdout if done.returncode == 0 else None

    def pass_trial(self, intent, how=None, saw="The built product ran cleanly."):
        main = self.git("rev-parse", "main")
        path = self.repo / ".ceo" / "trials" / f"{Path(intent).stem}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({
            "intent": intent, "main": main, "at": ceo.now(), "runs": True, "valid": True,
            "how_to_open": how or f"open {intent}", "saw": saw, "broken": [], "proof_cmd": "", "error": "", "fix_order": "",
        }))

    def use(self, intent):  # its CEO used the build of main as it stands and hands it over
        done = self.ceo(*hand(self, f"{Path(intent).stem.title()} — ready for you to try", "--intent", intent))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def book(self):
        done = self.ceo("board", "--name", "x", "--host", "here")
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_a_built_intent_closes_itself_once_every_proof_line_passed_with_one_try(self):
        self.file({"intents/money.md": MONEY, "plans/money.md": "# Money\n- orders/001-bills.md\n- orders/002-reminders.md\n",
                   "orders/001-bills.md": order("Bills are tracked", "intents/money.md #p1 finishes"),
                   "orders/002-reminders.md": order("Reminders are sent", "intents/money.md #p2 part")})
        self.land("001-bills", "002-reminders")
        self.idle_tick()
        self.assertIsNone(self.show("intents/money.closed"), "an intent with a step built by a part alone closed")
        self.file({"orders/003-reminders-end.md": order("Reminders end", "intents/money.md #p2 finishes")}, "file 003")
        self.idle_tick()
        self.assertIsNone(self.show("intents/money.closed"), "an intent with work still queued closed")
        self.land("003-reminders-end")
        self.assertEqual(self.ceo("proof", "intents/money.md", "#q2", "test -f intents/money.md").returncode, 0)
        self.pass_trial("intents/money.md", "open http://127.0.0.1:8080/money", "Bills and reminders loaded.")
        self.idle_tick()
        self.assertIsNone(self.show("intents/money.closed"), "a built intent closed over a proof line that has not passed")
        self.assertIsNone(self.show("book.jsonl"), "a try was written for an intent that is not proven")
        self.assertEqual(self.book()["book"]["intents"][0]["unproven"],
                         [dict(key="#q1", line="The owner pays a bill from his phone", state="not yet run", mover="ceo", said="")])
        self.assertEqual(self.ceo("proof", "intents/money.md", "#q1", "true").returncode, 0)
        verdict = self.repo / ".ceo/trials/money.json"
        verdict.write_text(json.dumps({**json.loads(verdict.read_text()), "runs": False, "valid": False, "command": ""}))  # it could not be tried
        early = self.ceo(*hand(self, "Money", "--intent", "intents/money.md"))
        self.assertEqual((early.returncode, "no trial passed" in early.stderr), (2, True), early.stderr)
        self.idle_tick()
        self.assertIsNone(self.show("intents/money.closed"), "a built intent closed without a passing trial")
        self.pass_trial("intents/money.md", "open http://127.0.0.1:8080/money", "Bills and reminders loaded.")
        self.idle_tick()
        self.assertEqual((self.show("intents/money.closed"), self.show("book.jsonl")), (None, None), "it closed, or he was asked, before its CEO used it")
        self.assertEqual([(p["state"], p["mover"]) for p in self.book()["book"]["intents"][0]["unproven"]], [("not used", "ceo")])
        self.use("intents/money.md")
        self.idle_tick()
        text = self.show("intents/money.closed")
        self.assertIsNotNone(text, "the tick did not close an intent whose every step is built or dropped")
        self.assertTrue(text.startswith("Built and closed by the tick at "), text)
        status = self.book()
        rows = [json.loads(line) for line in self.show("book.jsonl").splitlines() if line.strip()]
        self.assertEqual([r.get("intent") for r in rows], ["intents/money.md"], "the try row does not name intents/money.md")
        self.assertEqual([(i["intent"], i["state"]) for i in status["book"]["intents"]], [("intents/money.md", "built")],
                         "the closed built intent did not stay in the book while its try names it")
        self.assertEqual([(n["kind"], n["what"], n["intent"], n["shows"], n["used"]) for n in status["book"]["needs"]],
                         [("try", "Money — ready for you to try", "intents/money.md", "http://127.0.0.1:8080/money", USED)],
                         "the one try does not name its intent, its trial's link and what was used")
        self.assertNotIn("unproven", status["book"]["intents"][0], "a closed intent still says it is not proven")
        self.assertTrue(all("phase" not in one for one in status["maps"]), "the maps still carry the machine's phase word")
        self.idle_tick()
        self.assertEqual(len(self.git("log", "--format=%H", "main", "--", "intents/money.closed").split()), 1, "the done record was written twice")
        self.assertEqual(self.show("book.jsonl").count('"need"'), 1, "the try was asked twice")
        self.assertEqual(self.ceo("need", "done", "1").returncode, 0)
        self.assertNotIn("intents/money.md", [i["intent"] for i in self.book()["book"]["intents"]],
                         "the closed built intent stayed in the book after its last need was done")

    def test_an_intent_quiet_for_fourteen_days_is_put_to_its_ceo_once(self):
        self.file({"intents/quiet.md": QUIET, "orders/001-quiet.md": order("Quiet", "intents/quiet.md #p1 part")}, "filed long ago", days=20)
        self.run_dir("001-quiet").mkdir(parents=True, exist_ok=True)
        (self.run_dir("001-quiet") / "result.json").write_text(json.dumps({"state": "failed"}))
        self.idle_tick()
        status = (self.repo / "STATUS.md").read_text()
        self.assertEqual(status.count(LINE), 1, f"a quiet intent was not put to its CEO:\n{status}")
        (self.repo / "STATUS.md").write_text(status.replace(LINE + "\n", ""))  # the CEO read it and took it off
        self.idle_tick()
        self.assertNotIn(LINE, (self.repo / "STATUS.md").read_text(), "it was put to its CEO twice")
        self.file({"orders/002-quiet-next.md": order("Quiet next", "intents/quiet.md #p1 finishes")}, "file 002", days=16)
        self.idle_tick()
        self.assertIn(LINE, (self.repo / "STATUS.md").read_text(), "after a new filing, quiet again, it was not put to its CEO again")
        self.file({"orders/003-quiet-more.md": order("Quiet more", "intents/quiet.md #p1 part")}, "file 003")
        self.idle_tick()
        self.assertNotIn(LINE, (self.repo / "STATUS.md").read_text(), "a filing today left the quiet line standing")


    def test_an_order_in_review_keeps_an_intent_open_though_its_step_was_dropped(self):
        dropped = QUIET.replace("  - A quiet step #p1\n", "  - A quiet step #p1\n  - ~~A dropped step~~ #p2\n")
        self.file({"intents/quiet.md": dropped, "orders/001-finish.md": order("Finish", "intents/quiet.md #p1 finishes"),
                   "orders/002-dropped.md": order("Dropped", "intents/quiet.md #p2 finishes")})
        self.land("001-finish")
        self.pass_trial("intents/quiet.md")
        self.use("intents/quiet.md")
        self.run_dir("002-dropped").mkdir(parents=True)
        (self.run_dir("002-dropped") / "result.json").write_text(json.dumps({"order": "orders/002-dropped.md", "state": "done",
                                                                             "head": self.git("rev-parse", "HEAD")}))
        fd = ceo.claim(self.repo / ".ceo/locks/002-dropped.review")
        self.assertIsNotNone(fd)
        ceo.sign(fd)
        try:
            self.idle_tick()
            self.assertIsNone(self.show("intents/quiet.closed"), "an order of a dropped step was in review, yet the intent closed")
        finally:
            os.close(fd)
        self.idle_tick()  # its reviewer gone with no verdict written: still in review, as when a floor holds its review back
        self.assertIsNone(self.show("intents/quiet.closed"), "an order built and not yet judged let the intent close")
        (self.run_dir("002-dropped") / "review.json").write_text(json.dumps({"order": "orders/002-dropped.md", "verdict": "fails",
                                                                             "commit": self.git("rev-parse", "HEAD"), "findings": []}))
        self.idle_tick()
        self.assertIsNotNone(self.show("intents/quiet.closed"), "once its review ended the built intent did not close")

    def test_a_review_the_ram_floor_holds_back_keeps_its_intent_open(self):
        self.file({"intents/quiet.md": QUIET, "orders/001-finish.md": order("Finish", "intents/quiet.md #p1 finishes"),
                   "orders/002-extra.md": order("Extra", "intents/quiet.md #p1 part")})
        self.land("001-finish")
        built = self.ceo("run", "orders/002-extra.md", "--worker", self.model("build"))
        self.assertEqual(built.returncode, 0, built.stderr)
        self.file({"ceo.toml": (self.repo / "ceo.toml").read_text().replace("ram_floor_gb = 0", "ram_floor_gb = 1000000")}, "a RAM floor")
        self.pass_trial("intents/quiet.md")
        self.use("intents/quiet.md")
        held = self.ceo("review", "orders/002-extra.md", "--reviewer", self.model("clean"))  # as the tick's review child is held
        self.assertIn("below the RAM floor", held.stdout + held.stderr)
        self.idle_tick()
        self.assertFalse((self.run_dir("002-extra") / "review.json").exists())
        rows = [r for m in self.book()["maps"] for s in m["stages"] for r in s["orders"]]
        self.assertEqual(next(r["state"] for r in rows if r["number"] == "002"), "in review", "a built order its floor holds is not in review")
        self.assertIsNone(self.show("intents/quiet.closed"), "the tick closed the built intent while the RAM floor held its review back")

    def test_a_reviewed_order_awaiting_merge_reads_moving_until_stalled_or_refused(self):
        round2 = ("# Quiet: round 2\n\nORDER: 001\nROUND: 2\nREPLACES: orders/001-quiet.md\n\n"
                  + order_text("test -f built", title="")[1:])
        self.file({"intents/quiet.md": QUIET, "plans/quiet.md": "# Quiet\n- orders/001-quiet.md\n",
                   "orders/001-quiet.md": order("Quiet", "intents/quiet.md #p1 finishes"),
                   "orders/001-round-2.md": round2,
                   "orders/002-bug-7-fix.md": order_text("test -f built", title="Bug 7 fix")})
        head = self.git("rev-parse", "main")
        self.run_dir("001-quiet").mkdir(parents=True)
        (self.run_dir("001-quiet") / "result.json").write_text(json.dumps({"order": "orders/001-quiet.md", "state": "failed"}))
        run = self.run_dir("001-round-2")
        run.mkdir(parents=True)
        bug_run = self.run_dir("002-bug-7-fix")
        bug_run.mkdir(parents=True)
        base_result = {"order": "orders/001-round-2.md", "state": "done", "head": head, "pr": 1}
        (run / "result.json").write_text(json.dumps(base_result))
        (run / "review.json").write_text(json.dumps({"verdict": "survives", "commit": head}))
        (bug_run / "result.json").write_text(json.dumps({"order": "orders/002-bug-7-fix.md", "state": "done", "head": head, "pr": 2}))
        (bug_run / "review.json").write_text(json.dumps({"verdict": "survives", "commit": head}))

        def reading():
            status = self.book()
            step = status["book"]["intents"][0]["steps"][0]
            return (step["orders"][0]["state"], step["state"], step.get("why"), step.get("mover"),
                    status["book"]["intents"][0]["state"], status["book"]["fixes"])

        self.assertEqual(reading(), ("in review", "building", None, None, "building", {"built": 0, "building": 1, "stuck": 0}))
        # A CEO merge override over a failed review also reads moving until tried or refused.
        (run / "review.json").write_text(json.dumps({"verdict": "fails", "commit": head}))
        (run / "result.json").write_text(json.dumps({**base_result, "ceo_merge": {"decision": "d1", "head": head}}))
        self.assertEqual(reading()[:4], ("in review", "building", None, None))
        # A malformed ceo_merge without head stays held.
        (run / "result.json").write_text(json.dumps({"order": "orders/001-round-2.md", "state": "done", "ceo_merge": {"decision": "d1"}}))
        self.assertEqual(reading()[:4], ("held", "stuck", "stopped", "ceo"))
        # Stalled, door refused, stale review commit, or failed gate without override all stay stuck.
        (run / "result.json").write_text(json.dumps(base_result))
        (run / "review.json").write_text(json.dumps({"verdict": "survives", "commit": head}))
        stall = self.repo / ".ceo/stalls/001-round-2.json"
        stall.parent.mkdir(parents=True)
        stall.write_text(json.dumps({"slug": "001-round-2", "state": "survives"}))
        self.assertEqual(reading()[:4], ("held", "stuck", "stopped", "ceo"))
        stall.unlink()
        (run / "result.json").write_text(json.dumps({**base_result, "attention": "its pull request #1 was closed unmerged"}))
        self.assertEqual(reading()[:4], ("held", "stuck", "stopped", "ceo"))
        (run / "result.json").write_text(json.dumps(base_result))
        (run / "review.json").write_text(json.dumps({"verdict": "survives", "commit": "0" * 40}))
        self.assertEqual(reading()[:4], ("held", "stuck", "stopped", "ceo"))
        (run / "review.json").write_text(json.dumps({"verdict": "fails", "commit": head, "door": "Gate failed twice"}))
        self.assertEqual(reading()[:4], ("held", "stuck", "stopped", "ceo"))

    def test_an_intent_closed_by_hand_keeps_no_quiet_line(self):
        self.file({"intents/quiet.md": QUIET, "orders/001-quiet.md": order("Quiet", "intents/quiet.md #p1 part")}, days=20)
        self.run_dir("001-quiet").mkdir(parents=True)
        (self.run_dir("001-quiet") / "result.json").write_text(json.dumps({"state": "failed"}))
        self.idle_tick()
        self.assertIn(LINE, (self.repo / "STATUS.md").read_text())
        self.file({"intents/quiet.closed": "Closed by its CEO.\n"}, "close quiet by hand")
        self.idle_tick()
        self.assertEqual({"notice": LINE in (self.repo / "STATUS.md").read_text(),
                          "idle_entry": "intents/quiet.md" in json.loads((self.repo / ".ceo/idle.json").read_text())},
                         {"notice": False, "idle_entry": False}, "an intent closed by hand kept its quiet line or idle entry")

    def test_a_part_filed_before_recording_keeps_the_intent_open_and_fresh_proof_drops_its_need(self):
        self.file({"intents/quiet.md": QUIET + "- A proof line #q1\n",
                   "orders/001-finish.md": order("Finish", "intents/quiet.md #p1 finishes")})
        self.land("001-finish")
        self.assertEqual(self.ceo("proof", "intents/quiet.md", "#q1", "test -f plans/none.md || test -f intents/quiet.md").returncode, 0)
        self.pass_trial("intents/quiet.md")
        self.use("intents/quiet.md")
        real, calls = ceo_tick.record_on_main, []

        def run_with(before):
            def wrapped(*args, **kwargs):
                calls.append(args[1])
                before()
                return real(*args, **kwargs)
            with patch.dict(os.environ, self.env), patch.object(ceo_tick, "record_on_main", side_effect=wrapped), patch.object(
                    ceo_trial, "detached", return_value=True):  # the proof a merge makes due again is run here by hand
                book.close_built(self.repo)

        run_with(lambda: self.file({"orders/002-extra.md": order("Follow-up", "intents/quiet.md #p1 part")}, "file 002"))
        self.assertEqual(len(calls), 1)
        self.assertIsNone(self.show("intents/quiet.closed"), "a queued part filed before recording let the intent close")
        self.assertIn("intents/quiet.md", [i["intent"] for i in self.book()["book"]["intents"]])
        self.land("002-extra")
        self.pass_trial("intents/quiet.md")
        run_with(lambda: None)
        self.assertEqual(len(calls), 1, "a proof from before the last merge let the tick begin the close")
        self.assertEqual(self.ceo("proof", "intents/quiet.md", "#q1", "true").returncode, 0)
        self.pass_trial("intents/quiet.md")
        self.use("intents/quiet.md")
        def undone():  # the trial and the use stand on the main it moves to: the proof alone holds the close back
            self.assertEqual(self.ceo("proof", "intents/quiet.md", "#q1", "false").returncode, 1)
        run_with(undone)
        self.assertEqual(len(calls), 2)
        self.assertIsNone(self.show("intents/quiet.closed"), "a proof that failed while the close was recorded let the intent close")
        self.assertEqual(self.ceo("proof", "intents/quiet.md", "#q1", "true").returncode, 0)
        def merged():  # its own proof passes again there: the trial and the use, both of the build before, hold it back
            self.file({"orders/003-late.md": order("Late", "intents/quiet.md #p1 part")}, "file 003")
            self.land("003-late")
            self.assertEqual(self.ceo("proof", "intents/quiet.md", "#q1", "true").returncode, 0)
        run_with(merged)
        self.assertEqual(len(calls), 3)
        self.assertIsNone(self.show("intents/quiet.closed"), "a merge under the intent let an older trial and use close it")
        self.pass_trial("intents/quiet.md")
        self.use("intents/quiet.md")
        run_with(lambda: self.file({"README.md": "moved\n"}, "main moves"))
        self.assertEqual(len(calls), 4)
        self.assertIsNotNone(self.show("intents/quiet.closed"), "unrelated work held back an intent tried and used on its last build")
        self.assertEqual([(n["kind"], n["intent"]) for n in self.book()["book"]["needs"]], [("try", "intents/quiet.md")],
                         "a later try did not shut the earlier ones")
        self.assertIn("every proof line passed", self.show("intents/quiet.closed"))

    def test_an_unkeyed_step_keeps_a_built_intent_open_until_keyed_and_settled(self):
        self.file({"plans/quiet.md": "# Quiet\n- orders/001-finish.md\n",
                   "orders/001-finish.md": order("Finish", "intents/quiet.md #p1 finishes")})
        self.land("001-finish")
        self.assertEqual(self.ceo("say", "The first step is built; one step still needs its key.").returncode, 0)
        warning = "`intents/quiet.md` has 1 step line with no `#<key>` under `## Map`"
        for label, extra in (("same plan", "  - Deliver receipts\n"),
                             ("struck unkeyed", "  - ~~Deliver receipts~~\n"),
                             ("later unfiled plan", "### Later\n- plans/later.md — later\n  - Deliver receipts\n")):
            self.file({"intents/quiet.md": QUIET + extra}, label)
            self.idle_tick()
            status = self.book()
            self.assertIsNone(self.show("intents/quiet.closed"), f"{label}: unkeyed step let the intent close")
            self.assertIn("intents/quiet.md", [i["intent"] for i in status["book"]["intents"]], f"{label}: intent vanished")
            self.assertIn(warning, status["book"]["missing"], f"{label}: missing-key warning vanished")
            self.assertIn(f"- {warning}", (self.repo / "STATUS.md").read_text(), f"{label}: Held lost the missing-key line")
            self.assertTrue(any(r["state"] == "not filed" and not r.get("piece")
                                for m in status["maps"] if m["intent"] == "intents/quiet.md"
                                for s in m["stages"] for r in s["orders"]), f"{label}: unkeyed row was not drawn")
        self.file({"intents/quiet.md": QUIET + "  - Deliver receipts #p2\n"}, "key second step")
        self.idle_tick()
        self.assertIsNone(self.show("intents/quiet.closed"), "keyed unfinished step let the intent close")
        self.file({"intents/quiet.md": QUIET + "  - ~~Deliver receipts~~ #p2\n"}, "drop keyed second step")
        self.pass_trial("intents/quiet.md")
        self.use("intents/quiet.md")
        self.idle_tick()
        self.assertIsNotNone(self.show("intents/quiet.closed"), "intent stayed open once every step was keyed and built or dropped")

    def glance(self, status):
        """The page's project bars [(name, percent)] and its folded old CEOs [(name, why)] for one status file."""
        from datetime import datetime
        from test_phone_glance import Parts
        from tools import glance
        parts = Parts(glance.page([("repo.json", json.dumps(status))], datetime.fromisoformat(status["time"]), ""))
        names, rows = parts.said("pn"), parts.said("pc")
        return list(zip(names, rows)), list(zip(names[len(rows):], parts.said("pq")))

    def test_phone_and_wall_keep_an_open_intent_whose_map_step_still_needs_a_key(self):
        self.file({"plans/quiet.md": "# Quiet\n- orders/001-finish.md\n",
                   "orders/001-finish.md": order("Finish", "intents/quiet.md #p1 finishes")})
        self.land("001-finish")
        for label, extra, shown in (("same plan", "  - Deliver receipts\n", True),
                                    ("later unfiled plan", "### Later\n- plans/later.md — later\n  - Deliver receipts\n", True),
                                    ("struck unkeyed", "  - ~~Deliver receipts~~\n", False)):
            self.file({"intents/quiet.md": QUIET + extra}, label)
            status = self.book()
            item = next(i for i in status["book"]["intents"] if i["intent"] == "intents/quiet.md")
            self.assertEqual((item["merged"], item["planned"], item["state"]), (1, 1, "built"), label)
            self.assertEqual(self.glance(status), ([("x", "100%")], []) if shown else ([], [("x", "nothing open")]), label)

    def test_phone_and_wall_drop_a_closed_intent_whose_later_map_step_has_no_key(self):
        path = "intents/quiet.md"
        self.file({path: QUIET + "### Later\n- plans/later.md — later\n  - Deliver receipts\n",
                   "plans/quiet.md": "# Quiet\n- orders/001-finish.md\n",
                   "orders/001-finish.md": order("Finish", f"{path} #p1 finishes")})
        self.land("001-finish")
        need = self.ceo("need", "blocker", "Sign in to the receipts service", "--intent", path)
        self.assertEqual(need.returncode, 0, need.stderr)
        self.file({"intents/quiet.closed": "Closed by its CEO.\n"}, "close the intent by hand")
        status = self.book()
        self.assertFalse(next(m for m in status["maps"] if m["intent"] == path)["open"])
        item = next(i for i in status["book"]["intents"] if i["intent"] == path)
        self.assertEqual((item["state"], item.get("unkeyed")), ("built", None))
        self.assertEqual(self.glance(status), ([], [("x", "nothing open")]))

    def test_closing_a_proven_intent_refuses_an_unreadable_book(self):
        self.file({"intents/money.md": MONEY, "plans/money.md": "# Money\n- orders/001-bills.md\n- orders/002-reminders.md\n",
                   "orders/001-bills.md": order("Bills are tracked", "intents/money.md #p1 finishes"),
                   "orders/002-reminders.md": order("Reminders are sent", "intents/money.md #p2 finishes")})
        self.land("001-bills", "002-reminders")
        self.assertEqual(self.ceo("proof", "intents/money.md", "#q2", "test -f intents/money.md").returncode, 0)
        self.assertEqual(self.ceo("proof", "intents/money.md", "#q1", "true").returncode, 0)
        self.assertEqual(self.ceo("need", "taste", "Existing owner request").returncode, 0)
        self.assertEqual(self.ceo("say", "Both steps are built and both proof lines passed.").returncode, 0)
        self.pass_trial("intents/money.md")
        self.use("intents/money.md")
        before = self.git("rev-parse", "main")
        old = subprocess.check_output(["git", "show", "main:book.jsonl"], cwd=self.repo, env=self.env)
        oid = self.git("rev-parse", "main:book.jsonl")
        blob_path = self.repo / ".git" / "objects" / oid[:2] / oid[2:]
        saved = blob_path.read_bytes()
        try:
            blob_path.unlink()
            self.idle_tick()
            self.assertEqual(self.git("rev-parse", "main"), before, "closing moved main despite an unreadable book")
            self.assertIsNone(self.show("intents/money.closed"))
        finally:
            blob_path.write_bytes(saved)
        self.assertEqual(subprocess.check_output(["git", "show", "main:book.jsonl"], cwd=self.repo, env=self.env), old)
        self.idle_tick()
        self.assertIsNotNone(self.show("intents/money.closed"))
        after = subprocess.check_output(["git", "show", "main:book.jsonl"], cwd=self.repo, env=self.env)
        self.assertEqual(after, old, "the close wrote a try of its own")
        rows = [json.loads(line) for line in after.decode("utf-8").splitlines() if line]
        self.assertEqual([(r.get("need"), r.get("id")) for r in rows if "need" in r], [("taste", 1), ("try", 2)])


if __name__ == "__main__":
    unittest.main()
