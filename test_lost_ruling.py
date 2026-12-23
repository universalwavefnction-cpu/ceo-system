"""A ruling is never lost at save: the decider's answer is kept beside its stop and applied again without asking it. Its
check holds no lock, its gate passes once, and code that moves main asks its done-when once more. Real ticks of a stub
decider, as test_decide_ticks."""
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

    def commit(self, path, text="x\n"):
        (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / path).write_text(text)
        self.git("add", "-f", path)
        self.git("commit", "-qm", path)
        return self.git("rev-parse", "main")

    def gate(self, body=""):
        """A ./gate.sh on main that counts its runs; and a done-when that notes the commit it is asked on."""
        self.gates, self.heads = self.tmp / "gates", self.tmp / "heads"
        (self.repo / "gate.sh").write_text(f"#!/bin/sh\necho ran >> {shlex.quote(str(self.gates))}\n{body}\n")
        (self.repo / "gate.sh").chmod(0o755)
        self.git("add", "gate.sh")
        self.git("commit", "-qm", "the gate")
        return f"git rev-parse HEAD >> {shlex.quote(str(self.heads))}"

    def counted(self):
        return tuple(len(path.read_text().split()) if path.exists() else 0 for path in (self.gates, self.heads))

    def asked_on(self):
        return self.heads.read_text().split()

    def test_a_verdict_stands_across_records_and_code_asks_only_the_done_when_again(self):
        order = order_text(self.gate() + "\ntest -f better", title="Better")
        base = self.git("rev-parse", "main")
        for path, code in (("bugs/1.md", False), ("decisions.md", False), ("orders/001-round-2.md", False),
                           ("ceo_tool.py", True), ("orders/README.md", True), ("tools/x.md", True), ("VISION.md", True)):
            with self.subTest(path=path):
                moved = self.commit(path)
                self.assertEqual(ceo_ruling.recoded(self.repo, base, moved), moved if code else "")
                self.assertEqual(ceo_ruling.recoded(self.repo, moved, base), base, "main went back")
                self.git("reset", "-q", "--hard", base)
        writes = {"orders/010-better.md": order, "decisions.md": "y\n"}
        folder = self.repo / ".ceo/decisions" / decisions.identity(self.stall)
        ask = lambda on, raw="{}", timeout=60, **more: ceo_ruling.verdict(self.repo, self.stall, raw, on, writes, order, timeout, **more)
        with patch.dict(os.environ, self.env):
            with self.assertRaises(ceo_ruling.Unchecked) as owed:
                ask(base, timeout=None)
            self.assertEqual((owed.exception.args, self.counted()), ((False, base, writes, order), (0, 0)))
            self.assertIsNone(ask(base))
            self.assertFalse(folder.exists(), "a check alone made its stop a folder")
            folder.mkdir(parents=True)
            self.gates.unlink()
            self.heads.unlink()
            self.assertIsNone(ask(base))
            self.assertIsNone(ask(self.commit("bugs/1.md"), timeout=None), "the verdict did not stand across records")
            self.assertEqual((self.counted(), self.asked_on()), ((1, 1), [base]))
            code = self.commit("ceo_tool.py")
            tip = self.commit("bugs/2.md")
            with self.assertRaises(ceo_ruling.Unchecked) as owed:
                ask(tip, timeout=None)
            self.assertEqual(owed.exception.args[:2], (True, tip))
            self.assertIsNone(ask(tip, timeout=None, again=True), "a done-when asked again once was owed once more")
            self.assertIsNone(ask(tip))
            self.assertEqual((self.counted(), self.asked_on()), ((1, 2), [base, code]), "main's code last changed there")
            self.assertIsNone(ask(self.commit("bugs/3.md"), timeout=None))
            self.assertIsNone(ask(tip, raw='{"other": 1}'))
            self.assertEqual(self.counted(), (2, 3), "a verdict was reused for another answer")
            path = folder / "checked.json"
            ceo.write_json(path, {**{key: ceo.read_json(path)[key] for key in ("answer", "refused")}, "base": base})
            self.assertIsNone(ask(tip, raw='{"other": 1}'))
            self.assertEqual(self.counted(), (2, 4), "a pass an older kernel kept ran the gate again")

    def test_a_refused_gate_runs_again_only_where_code_moved_main(self):
        order = order_text(self.gate("test -f fixed") + "\ntest -f better", title="Better")
        base, writes = self.git("rev-parse", "main"), {"orders/010-better.md": order}
        (self.repo / ".ceo/decisions" / decisions.identity(self.stall)).mkdir(parents=True)
        ask = lambda on: ceo_ruling.verdict(self.repo, self.stall, "{}", on, writes, order, 60)
        with patch.dict(os.environ, self.env):
            for _ in range(2):
                self.assertIn("./gate.sh exited 1", ask(base))
            self.assertIn("./gate.sh exited 1", ask(self.commit("bugs/1.md")))
            self.assertEqual(self.counted(), (1, 0), "a refusal was not kept")
            self.assertIsNone(ask(self.commit("fixed")))
            self.assertIsNone(ask(self.commit("ceo_tool.py")))
        self.assertEqual(self.counted(), (2, 2))

    def test_code_that_moves_main_under_every_check_costs_one_more_done_when_and_no_gate(self):
        noted = self.gate()
        land = (f"n=$(wc -l < {shlex.quote(str(self.heads))}); cd {shlex.quote(str(self.repo))}; echo $n > ceo_tool.py; git add ceo_tool.py\n"
                "git -c user.name=r -c user.email=r@example.invalid commit -qm code\nexit 1")
        raw = answer("revise", order=order_text(noted + "\n" + land, title="Better"))
        with patch.dict(os.environ, self.env):
            entry = decisions.apply(self.repo, self.stall, raw, 60)
        self.assertEqual(entry["decision"], "revise", entry)
        self.assertTrue(self.landed("revise"))
        self.assertEqual(self.counted(), (1, 2))

    def test_no_lock_of_the_project_is_held_while_a_ruling_is_checked(self):
        raw, seen, run = answer("round", order=order_text(self.gate() + "\ntest -f better")), [], ceo_ruling.ran
        locks = (".ceo/asks.lock", ".ceo/record.lock", ".ceo/locks/ceo-pen.turn")
        def watched(*args):
            seen.append([lock for lock in locks if ceo.held(self.repo / lock)])
            return run(*args)
        with patch.dict(os.environ, self.env), patch.object(ceo_ruling, "ran", watched):
            self.assertEqual(decisions.apply(self.repo, self.stall, raw, 60)["decision"], "round")
        self.assertEqual(seen, [[], []])

    def test_a_check_killed_after_its_gate_passed_runs_no_second_gate(self):
        raw = answer("round", order=order_text(self.gate() + "\ntest -f better"))
        with patch.dict(os.environ, self.env):
            with patch.object(ceo_ruling, "probe", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
                decisions.apply(self.repo, self.stall, raw, 60)
            self.assertFalse(self.landed("round"))
            self.commit("ceo_tool.py")
            self.assertEqual(decisions.apply(self.repo, self.stall, raw, 60)["decision"], "round")
        self.assertEqual(self.counted(), (1, 1))

    def test_the_owners_word_overtakes_a_ruling_only_when_its_decider_did_not_read_it(self):
        self.stall["last_progress"] = time.time() - 600  # a stop the guard hands over keeps its record's own time
        folder = self.repo / ".ceo/decisions" / decisions.identity(self.stall)
        folder.mkdir(parents=True)
        ceo.write_json(folder / "stall.json", self.stall)
        said, words = self.run_dir("001-stopped") / "owner.json", []
        def say(word):
            words.append({"decision": "a" * 64, "question": "Which?", "answer": word, "time": ceo.now()})
            ceo.write_json(said, {"words": words})
        self.payload.write_text(answer("cut"))
        self.configure("answer")
        self.release.touch()
        say("Follow plan B.")
        before = self.git("rev-parse", "main")
        with patch.dict(os.environ, self.env):
            with kernel_patch("record_on_main", side_effect=ceo.Refused("main unavailable")), self.assertRaises(ceo.Refused):
                decisions.run(self.repo, folder.name, 60)
            self.assertIn("Follow plan B.", self.captured.read_text(), "the decider was not asked with the owner's word")
            self.assertFalse(decisions.superseded(self.repo, self.stall, "main"), "a ruling that read the word was dropped")
            say("No, plan C.")
            decisions.run(self.repo, folder.name, 60)
        self.assertEqual((self.asked(), self.git("rev-parse", "main")), (1, before), "a ruling landed over a later word")
        self.assertEqual(ceo.read_json(folder / "applied.json", None), {})
        (folder / "heard.json").unlink()  # a ruling kept with no count of what it read: any word since the stop is later
        self.assertTrue(decisions.superseded(self.repo, self.stall, "main"))

    def test_the_owners_word_said_during_the_check_wins_and_one_said_before_the_ruling_does_not(self):
        self.stall["last_progress"] = time.time() - 600
        said, run = self.run_dir("001-stopped") / "owner.json", ceo_ruling.ran
        word = {"decision": "a" * 64, "question": "Which?", "answer": "Follow plan B.", "time": ceo.now()}
        ceo.write_json(said, {"words": [word]})
        def answered(*args):
            ceo.write_json(said, {"words": [word, {**word, "answer": "No, plan C.", "time": ceo.now()}]})
            return run(*args)
        raw, before = answer("round", order=order_text("test -f better")), self.git("rev-parse", "main")
        with patch.dict(os.environ, self.env):
            with patch.object(ceo_ruling, "ran", answered):
                self.assertEqual(decisions.apply(self.repo, self.stall, raw, 60), {})
            self.assertEqual(self.git("rev-parse", "main"), before, "a ruling landed over the owner's word")
            self.assertEqual(decisions.apply(self.repo, {**self.stall, "since": "later"}, raw, 60)["decision"], "round")


def load_tests(loader, tests, pattern):  # only this file's own tests, not those LostRuling inherits
    return unittest.TestSuite(LostRuling(name) for name in sorted(vars(LostRuling)) if name.startswith("test_"))


if __name__ == "__main__":
    unittest.main()
