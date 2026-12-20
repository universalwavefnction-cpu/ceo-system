"""A ruling is never lost at save: the decider's answer is kept beside its stop and applied again without asking it, and
the check's verdict is reused while main moved only by records. Real ticks of a stub decider, as test_decide_ticks."""
import json
import os
import shlex
import time
import unittest
from unittest.mock import patch

import ceo
import ceo_decisions as decisions
import ceo_ruling
from test_ceo import kernel_patch, order_text
from test_decide_records import answer
import test_decide_ticks


class LostRuling(test_decide_ticks.RealTicks):
    def probe(self):
        """A revision whose done-when, which the check runs, lands a record commit on main each time it runs."""
        self.probes = self.tmp / "probes"
        return (f"echo ran >> {shlex.quote(str(self.probes))}\n"
                f"git -C {shlex.quote(str(self.repo))} -c user.name=r -c user.email=r@example.invalid "
                "commit -q --allow-empty -m 'The book: a record'\ntest -f better")

    def ran(self):
        return len(self.probes.read_text().split()) if self.probes.exists() else 0

    def asked(self):
        return int(self.count.read_text()) if self.count.exists() else 0

    def landed(self, decision):
        return decision in self.git("log", "-1", "--format=%s", "--grep", "CEO 001-stopped", "main")

    def test_a_ruling_that_meets_a_main_moved_by_records_lands_with_one_check(self):
        self.launch("revise", raw=answer("revise", order=order_text(self.probe(), title="Better")))
        self.release.touch()
        deadline = time.monotonic() + 150
        while not self.landed("revise") and time.monotonic() < deadline:
            time.sleep(1)
            self.idle_tick("--timeout", "75")
        self.assertTrue(self.landed("revise"), f"the ruling was lost at save: asked {self.asked()}, checked {self.ran()}")
        self.assertEqual(self.asked(), 1, "the decider was asked again for one stop")
        self.assertLessEqual(self.ran(), 2, "the check ran again though main moved only by records")
        kept = ceo.read_json(self.folder / "checked.json")
        self.assertIsNone(kept["refused"], kept)
        self.assertEqual(json.loads(ceo_ruling.kept_answer(self.folder))["decision"], "revise")

    def test_a_save_refused_outright_is_applied_again_on_the_next_pass_without_the_decider(self):
        self.payload.write_text(answer("cut"))
        self.configure("answer")
        self.release.touch()
        folder = self.repo / ".ceo/decisions" / decisions.identity(self.stall)
        folder.mkdir(parents=True)
        ceo.write_json(folder / "stall.json", self.stall)
        before = self.git("rev-parse", "main")
        with patch.dict(os.environ, self.env), kernel_patch("record_on_main", side_effect=ceo.Refused("main unavailable")):
            with self.assertRaisesRegex(ceo.Refused, "main unavailable"):
                decisions.run(self.repo, folder.name, 60)
        self.assertEqual((self.asked(), self.git("rev-parse", "main")), (1, before), "the refused save moved main")
        self.assertFalse((folder / "applied.json").exists(), "a receipt was written before main held the ruling")
        self.assertEqual(json.loads(ceo_ruling.kept_answer(folder))["decision"], "cut", "the answer was not kept")
        with patch.dict(os.environ, self.env):
            decisions.run(self.repo, folder.name, 60)
        self.assertEqual(self.asked(), 1, "the decider was asked again for a ruling it already gave")
        self.assertTrue(self.landed("cut"), "the kept ruling did not reach main")
        self.assertEqual(ceo.read_json(folder / "applied.json")["decision"], "cut")
        self.assertTrue((self.repo / "orders/001-stopped.cut").exists())

    def test_a_verdict_is_reused_only_across_records(self):
        base = self.git("rev-parse", "main")
        stall, writes = self.stall, {"orders/010-better.md": "x", "decisions.md": "y"}
        (self.repo / "bugs").mkdir()
        (self.repo / "bugs/1.md").write_text("# Bug 1\n")
        (self.repo / "STATUS.md").write_text("status\n")
        self.git("add", "bugs", "STATUS.md")
        self.git("commit", "-qm", "records")
        records = self.git("rev-parse", "main")
        self.assertTrue(ceo_ruling.records_only(self.repo, base, records, stall, writes))
        for path, why in (("ceo_tool.py", "code"), ("orders/001-round-2.md", "its own family"),
                          ("decisions.md", "a file the ruling writes"), ("tools/x.md", "a nested file outside the records")):
            with self.subTest(why=why):
                (self.repo / path).parent.mkdir(exist_ok=True)
                (self.repo / path).write_text(why + "\n")
                self.git("add", path)
                self.git("commit", "-qm", why)
                self.assertFalse(ceo_ruling.records_only(self.repo, records, self.git("rev-parse", "main"), stall, writes), why)
                self.git("reset", "-q", "--hard", records)
        self.assertFalse(ceo_ruling.records_only(self.repo, records, base, stall, writes), "main went back")
        folder = self.repo / ".ceo/decisions" / decisions.identity(stall)
        folder.mkdir(parents=True)
        calls = []
        check = lambda: calls.append(1)
        ceo_ruling.verdict(self.repo, stall, "{}", base, writes, check)
        ceo_ruling.verdict(self.repo, stall, "{}", records, writes, check)
        self.assertEqual(len(calls), 1, "the verdict was not reused across records")
        ceo_ruling.verdict(self.repo, stall, '{"other": 1}', records, writes, check)
        self.assertEqual(len(calls), 2, "a verdict was reused for another answer")
        def refuse():
            calls.append(1)
            raise ceo.Refused("the drafted done-when is broken")
        for _ in range(2):
            with self.assertRaisesRegex(ceo.Refused, "broken"):
                ceo_ruling.verdict(self.repo, stall, "[]", base, writes, refuse)
        self.assertEqual(len(calls), 3, "a refusal was not kept with its base")


def load_tests(loader, tests, pattern):  # only this file's own tests, not those LostRuling inherits
    return unittest.TestSuite(LostRuling(name) for name in sorted(vars(LostRuling)) if name.startswith("test_"))


if __name__ == "__main__":
    unittest.main()
