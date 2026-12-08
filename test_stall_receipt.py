"""A failed round's stall stays until the decision that answers it is received, whatever a lagging folder shows: the
failed round and its successor each in the folder only, on origin only, in both and in neither, and a different order
at the successor's path in the folder. Real git, a real origin and the decider's own receipt; no model is asked."""
import json
import time
import unittest
from unittest import mock

import ceo
import ceo_decisions
import test_fix  # by module: a test class imported by name would run its tests here too

FAILED, NEXT = "001-round-2", "001-round-3"
order_text = test_fix.order_text
TEXT = {FAILED: order_text("Failed round", head="ROUND: 2"),
        NEXT: order_text("Next round", head=f"ORDER: 001\nROUND: 3\nREPLACES: orders/{FAILED}.md")}
FOREIGN = order_text("Another order, unpublished", head="ROUND: 1")
PLACES = ("local", "origin", "both", "neither")


class StallReceipt(test_fix.FixCase):
    commit, records = test_fix.Cases.commit, test_fix.Cases.records

    def stalls(self):
        """The stalls 46 minutes on, the failed round eligible since this pass; a stall reader of its own, for a
        round no tree holds has no row."""
        ceo.readiness(self.repo, {FAILED: ""})
        rows = ceo.stall_snapshot(self.repo, ceo.ready_times(self.repo))
        ceo.record_stalls(self.repo, rows, time.time() + 46 * 60, 45)
        return sorted(path.stem for path in (self.repo / ".ceo/stalls").glob("*.json"))

    def publish(self, files, message):
        """Push files to origin's main from a clone of the CEO's own, then fetch it into the folder."""
        for name, text in files.items():
            (self.publisher / name).parent.mkdir(exist_ok=True)
            (self.publisher / name).write_text(text)
        self.git("add", "-A", repo=self.publisher)
        self.git("commit", "-qm", message, "--allow-empty", repo=self.publisher)
        self.git("push", "-q", "origin", "main", repo=self.publisher)
        self.git("fetch", "-q", "origin")

    def table(self, name, failed, after, foreign=False, waited=False):
        """(stalls with no receipt, stalls once a decision on the failed round has its receipt or None). Waited: that
        decision is a wait, and only then does origin publish the next round."""
        self.project(name)
        base = self.commit()
        origin = self.tmp / f"{name}.git"
        self.git("init", "-q", "--bare", "-b", "main", str(origin))
        self.git("remote", "add", "origin", str(origin))
        self.git("push", "-q", "origin", "main")
        self.publisher = self.tmp / f"{name}-publisher"
        self.git("clone", "-q", str(origin), str(self.publisher))
        self.publish({f"orders/{slug}.md": TEXT[slug] for slug, where in ((FAILED, failed), (NEXT, after))
                      if where in ("origin", "both")}, "The rounds origin publishes")
        self.git("checkout", "-qb", "owner-work", base)  # the folder lags origin, on a branch of its own
        for slug, where in ((FAILED, failed), (NEXT, after)):
            if where in ("local", "both"):
                (self.repo / f"orders/{slug}.md").write_text(TEXT[slug])
        if foreign:
            (self.repo / f"orders/{NEXT}.md").write_text(FOREIGN)
        self.records(FAILED, base)
        before = self.stalls()
        if before != [FAILED]:
            return before, None
        stall = json.loads((self.repo / f".ceo/stalls/{FAILED}.json").read_text())
        key = ceo_decisions.identity(stall)
        folder = self.repo / ".ceo/decisions" / key
        folder.mkdir(parents=True)
        ceo_decisions.write_json(folder / "stall.json", stall)  # as dispatch() writes it before the decider starts
        entry = dict(id=key, time=ceo_decisions.now("microseconds"), order=f"orders/{FAILED}.md", stop=stall,
                     decision="wait" if waited else "round", reason="Wait." if waited else "The next round is filed.")
        journal = self.publisher / "decisions.md"
        old = journal.read_text() if journal.exists() else ""
        self.publish({"decisions.md": old + "- " + json.dumps(entry) + "\n"}, f"CEO {FAILED}: round")
        with mock.patch.object(ceo_decisions, "run_bounded", side_effect=AssertionError("a model was asked")):
            ceo_decisions.run(self.repo, key, 30)  # the decider's own path: it finds its line and saves its receipt
        self.assertEqual(ceo_decisions.read_json(folder / "applied.json"), entry, "the decider saved no receipt")
        if waited:
            self.publish({f"orders/{NEXT}.md": TEXT[NEXT]}, "A next round no decision filed")
        return before, self.stalls()

    def test_a_failed_rounds_stall_ends_only_with_a_received_decision_that_files_cuts_or_merges(self):
        cases = [(failed, after, False) for failed in PLACES for after in PLACES]
        cases += [(failed, "origin", True) for failed in ("local", "origin", "both")]
        cases += [("both", "neither", "waited")]  # a wait is no answer to a next round origin publishes after it
        for number, (failed, after, foreign) in enumerate(cases):
            # A failed round no tree holds is no order. One both trees hold with its successor, alike, has ended.
            # Every other keeps its stall until a decision on it that files, cuts or merges has its receipt; then
            # only a round origin publishes, with a successor origin publishes, ends. A wait's receipt ends none.
            gone = failed == "neither" or (failed, after, foreign) == ("both", "both", False)
            want = ([] if gone else [FAILED], None if gone else
                    [] if failed in ("origin", "both") and after in ("origin", "both") else [FAILED])
            with self.subTest(failed=failed, next=after, foreign=foreign):
                self.assertEqual(self.table(f"case-{number}", failed, after, foreign is True, foreign == "waited"),
                                 want)


if __name__ == "__main__":
    unittest.main()
