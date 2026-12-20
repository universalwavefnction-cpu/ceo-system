"""The CEO's merge through the door: a run whose review failed, one whose done-when failed, a decision that survives a restart."""
import json
import os
import shlex
import subprocess
import sys
from unittest import mock

import ceo
import ceo_decisions as decisions
from ceo import held
from test_ceo import order_text
from test_door import DoorCase, KERNEL


MERGE_CEO = r'''
import json, sys
from pathlib import Path
here, brief = Path(sys.argv[1]), sys.stdin.read()
n = len(list(here.glob("brief-*"))) + 1
(here / f"brief-{n}").write_text(brief)
modes = (here / "modes").read_text().split()
review = json.loads(brief.split("Quoted records:\n", 1)[1]).get("review.json") or {}
accepts = [{"claim": one["claim"], "why": "The owner accepts it: it does not hold this order."}
           for one in review.get("findings", []) if one.get("counts")]
print(json.dumps({"merge": {"decision": "merge", "reason": "Its done-when passed; the owner said merge it.",
                            "accepts": accepts},
                  "ask": {"decision": "ask", "reason": "The door could not merge it.", "question": "What now?",
                          "pick": "Cut it.", "why_yours": "The signed intent says nothing of a door that cannot merge.",
                          "kind": "blocker", "act": "Unlock the protected branch"}}
                 [modes[min(n, len(modes)) - 1]]))
'''


class CeoMerge(DoorCase):
    def scene(self, slug, done_when, modes=("merge",), moved="moved.txt", gate_body="", reviewer="doubt", timeout=1800):
        self.gate(gate_body)
        self.slug, self.ran = slug, self.tmp / "done-when-ran"
        text = order_text(f"{done_when} && git rev-parse HEAD >> {shlex.quote(str(self.ran))}").replace(
            "\n## Goal", "\nRevises: orders/000-prior.md\n\n## Goal", 1)  # already revised: at round_cap=1 a failed review goes to the CEO
        self.commit_order(f"{slug}.md", text)
        self.ceo("run", f"orders/{slug}.md", "--worker", self.model("own"))
        if self.read(slug)["state"] == "done":
            self.ceo("review", f"orders/{slug}.md", "--reviewer", self.model(reviewer), f"--timeout={timeout}")
        self.briefs = self.tmp / "ceo-model"
        self.briefs.mkdir()
        (self.briefs / "modes").write_text(" ".join(modes))
        script = self.briefs / "ceo.py"
        script.write_text(MERGE_CEO)
        command = shlex.join([sys.executable, str(script), str(self.briefs)])
        conf = self.repo / "ceo.toml"
        conf.write_text(f"{conf.read_text()}round_cap=1\nstall_minutes=0\nceo={json.dumps(command)}\n")
        (self.repo / moved).write_text("main moved after the run\n")
        self.commit_all("the CEO, and main moves")
        self.waiting = self.repo / ".ceo" / "waiting" / f"{slug}.json"

    def asked(self):
        return sorted(self.briefs.glob("brief-*"))

    def decided(self):
        text = subprocess.run(["git", "--git-dir", str(self.origin), "show", "main:decisions.md"],
                              capture_output=True, text=True, env=self.env).stdout
        return decisions.entries(text)

    def on_main(self, commit):
        return subprocess.run(["git", "--git-dir", str(self.origin), "merge-base", "--is-ancestor", commit,
                               "refs/heads/main"], capture_output=True, env=self.env).returncode == 0

    def door_tests(self):
        log = self.run_dir(self.slug) / "door.log"
        return log.read_text().count("door: its done-when block on the joined commit") if log.exists() else 0

    def merge_events(self):
        return [one for one in ceo.events(self.repo)[0] if one["event"] == "merge" and one["slug"] == self.slug]

    def test_the_ceos_merge_lands_a_run_whose_review_failed_after_the_door_tests_the_joined_commit(self):
        entered = self.tmp / "gate-entered"
        self.scene("901-merged", "test -f 901-merged.txt", gate_body=
                   f"touch {shlex.quote(str(entered))}\nwhile test ! -e {shlex.quote(str(self.release))}; do sleep .05; done")
        review = self.read(self.slug, "review.json")
        self.assertEqual(review["verdict"], "fails")
        self.assertTrue(any(one["counts"] for one in review["findings"]))
        ceo.note(self.repo, self.slug, attention="An earlier door block")
        self.tick_while(entered.exists, "the door reached its gate")
        self.assertNotIn("attention", self.read(self.slug))
        with mock.patch.dict(os.environ, self.env):
            self.assertTrue(ceo.stall_snapshot(self.repo)[self.slug]["waiting"])
        for _ in range(3):
            self.tick()
        self.assertEqual(len(self.asked()), 1, "the working door caused another CEO decision")
        self.release.touch()
        self.tick_while(lambda: self.settled(self.slug), "the CEO's merge landed the run")
        for _ in range(3):
            self.tick()
        result, entries = self.read(self.slug), self.decided()
        joined = self.on_origin(f"{result['merged']}^2")
        self.assertNotEqual(joined, result["head"])
        self.assertEqual(self.ran.read_text().split()[-1], joined)
        self.assertEqual(self.marks.read_text().split(), [joined])
        self.assertEqual(self.server()[0]["state"], "MERGED")
        self.assertTrue(self.on_main(result["merged"]) and self.on_main(result["head"]))
        self.assertEqual([one["decision"] for one in entries], ["merge"])
        self.assertEqual(entries[0]["head"], result["head"])
        self.assertEqual({one["claim"] for one in entries[0]["accepts"]},
                         {one["claim"] for one in review["findings"] if one["counts"]})
        self.assertEqual(result["ceo_merge"], dict(decision=entries[0]["id"], head=result["head"], time=entries[0]["time"]))
        self.assertEqual((len(self.asked()), self.door_tests(), len(self.merge_events())), (1, 1, 1))
        self.assertIn(entries[0]["reason"], self.merge_events()[0]["sentence"])
        self.assertEqual(self.read(self.slug, "review.json"), review, "the CEO rewrote the review")
        self.assertEqual(len(self.server()[0]["reviews"]), 1)

    def test_the_ceos_merge_of_a_run_whose_done_when_failed_is_refused_and_nothing_merges(self):
        self.scene("902-refused", "test -f other.txt")
        self.assertEqual(self.read(self.slug)["state"], "failed")
        self.tick_while(self.waiting.exists, "the refused merge became an ask")
        for _ in range(3):
            self.tick()
        entries, briefs = self.decided(), self.asked()
        self.assertEqual(entries[0]["decision"], "ask")  # its echo waits for no one past stall_minutes: the decider again
        self.assertTrue(entries[0]["reason"].startswith(decisions.REFUSED))
        self.assertNotIn("merge", [one["decision"] for one in entries])
        self.assertGreaterEqual(len(briefs), 2)
        self.assertIn("The kernel refused your last answer", briefs[1].read_text())
        self.assertFalse(self.on_main(self.read(self.slug)["head"]))
        self.assertEqual((self.server(), self.door_tests(), self.merge_events()), ([], 0, []))
        self.assertNotIn("ceo_merge", self.read(self.slug))

    def test_a_ceo_merge_posts_a_blocked_review_and_still_tests_the_join(self):
        self.scene("905-blocked", "test -f 905-blocked.txt", reviewer="endless", timeout=1)
        review = self.read(self.slug, "review.json")
        self.assertEqual((review["verdict"], review["posted"]), ("blocked", None))
        self.tick_while(lambda: self.settled(self.slug), "the blocked review was overridden")
        self.tick()
        self.wait_for(lambda: not held(self.repo / ".ceo" / "locks" / "door.lock"), "the door ended")
        self.assertFalse((self.run_dir(self.slug) / "vision.json").exists())
        self.assertEqual(self.decided()[0]["accepts"], [])
        self.assertEqual(self.read(self.slug, "review.json")["verdict"], "blocked")
        posted = self.server()[0]["reviews"]
        self.assertEqual(len(posted), 1)
        self.assertIn("review: blocked", posted[0])
        self.assertEqual((len(self.asked()), self.door_tests(), len(self.marks.read_text().split())), (1, 1, 1))

    def test_a_joined_done_when_that_fails_goes_back_to_the_ceo_and_is_never_tried_again(self):
        self.scene("903-blocked", "test -f 903-blocked.txt && test ! -e blocker", ("merge", "ask"), "blocker")
        self.tick_while(self.waiting.exists, "the door failure went back to the CEO")
        for _ in range(3):
            self.tick()
        result, entries, briefs = self.read(self.slug), self.decided(), self.asked()
        failure = "its done-when block exited 1 on the joined commit"
        self.assertIn(failure, result["attention"])
        self.assertEqual(result["ceo_merge"]["outcome"], result["attention"])
        self.assertTrue(result["ceo_merge"]["tried"])
        self.assertFalse(ceo.ceo_merge_pending(result))
        self.assertEqual([one["decision"] for one in entries], ["merge", "ask"])
        self.assertEqual(len(briefs), 2)
        self.assertIn(failure, briefs[1].read_text())
        self.assertEqual(self.server()[0]["state"], "OPEN")
        self.assertFalse(self.on_main(result["head"]))
        self.assertFalse(self.marks.exists(), "the gate ran after the done-when failed")
        self.assertEqual(self.door_tests(), 1)
        receipt = self.repo / ".ceo" / "decisions" / entries[0]["id"] / "applied.json"
        receipt.unlink()
        self.tick_while(receipt.exists, "the old merge decision replayed")
        for _ in range(3):
            self.tick()
        self.assertEqual(self.read(self.slug)["ceo_merge"], result["ceo_merge"])
        self.assertEqual(self.read(self.slug)["attention"], result["attention"])
        self.assertEqual((len(self.asked()), len(self.decided()), self.door_tests(), len(self.merge_events())), (2, 2, 1, 1))
        self.assertTrue(self.waiting.exists())
        self.assertEqual(self.server()[0]["state"], "OPEN")

    def test_a_failed_ceo_merge_gate_carries_its_cause_and_last_twenty_lines_to_attention_the_stop_and_status(self):
        slug = "906-gate-tail"
        gate = (
            "i=1; while [ $i -le 5 ]; do printf 'gate-early-%02d\\n' $i; i=$((i + 1)); done\n"
            "while [ $i -le 43 ]; do printf 'gate-tail-%02d\\n' $i; i=$((i + 1)); done\n"
            "printf '## Fake heading\\r\\n'\n"
            "echo 'gate-stderr-45: over its cap' >&2\n"
            "printf '\\n   \\n'\n"
            "exit 1"
        )
        self.scene(slug, f"echo done-when-ok && test -f {slug}.txt", ("merge", "ask"), gate_body=gate)
        self.tick_while(self.waiting.exists, "the gate failure went back to the CEO")
        self.tick()
        result, briefs = self.read(slug), self.asked()
        joined, = self.marks.read_text().splitlines()
        prefix = f"./gate.sh exited 1 on the joined commit {joined}: gate-test: "
        self.assertTrue(result["attention"].startswith(prefix), result["attention"])
        self.assertEqual(result["door_refusal"]["cause"], "gate-test")
        self.assertEqual(result["door_refusal"]["evidence"]["output"][-3:], ["gate-tail-43", "## Fake heading", "gate-stderr-45: over its cap"])
        self.assertNotIn("door_failures", result)  # the CEO's own merge: its one try, back to the CEO
        self.assertEqual(result["ceo_merge"]["outcome"], result["attention"])
        self.assertNotIn("\n", result["attention"])
        self.assertNotIn("\r", result["attention"])
        records = json.loads(briefs[1].read_text().split("Quoted records:\n", 1)[1])
        for text in (result["attention"], records["stall"]["last_log"]):
            self.assertNotIn("done-when-ok", text)
            for early in ("gate-early-01", "gate-early-05", "gate-tail-25"):
                self.assertNotIn(early, text)
            for kept in ("gate-tail-26", "gate-tail-43", "## Fake heading", "gate-stderr-45: over its cap"):
                self.assertIn(kept, text)
        held_line = f"- `orders/{slug}.md` is held: {result['attention']}"
        status = (self.repo / "STATUS.md").read_text().splitlines()
        self.assertIn(held_line, status)
        self.assertNotIn("## Fake heading", status)
        (self.repo / "orders" / f"{slug}.cut").touch()
        self.tick()
        self.assertNotIn(held_line, (self.repo / "STATUS.md").read_text().splitlines())

    def test_a_failed_ceo_merge_gate_keeps_silent_failures_clean_and_caps_long_tails(self):
        for slug, gate, marker in (
            ("907-silent", "exit 1", None),
            ("908-long", "printf '%5000s\\n' x | tr ' ' a\necho 'final-cap-line'\nexit 1", "final-cap-line"),
        ):
            with self.subTest(slug=slug):
                case = CeoMerge()
                case.setUp()
                try:
                    case.scene(slug, f"echo done-when-noise && test -f {slug}.txt", ("merge", "ask"), gate_body=gate)
                    case.tick_while(case.waiting.exists, f"{slug} went back to the CEO")
                    result, briefs = case.read(slug), case.asked()
                    joined, = case.marks.read_text().splitlines()
                    base = f"./gate.sh exited 1 on the joined commit {joined}"
                    stall = json.loads(briefs[1].read_text().split("Quoted records:\n", 1)[1])["stall"]
                    if marker is None:
                        self.assertEqual(result["attention"], base + ": gate-test: (no output)")
                        self.assertNotIn("done-when-noise", result["attention"])
                        self.assertNotIn("done-when-noise", stall["last_log"])
                    else:
                        self.assertTrue(result["attention"].startswith(base + ": "))
                        self.assertLessEqual(len(result["attention"]) - len(base + ": "), 4000)
                        self.assertTrue(result["attention"].endswith(marker))
                        self.assertTrue(stall["last_log"].endswith(marker))
                finally:
                    self.assertTrue(case.doCleanups(), "fixture cleanup failed")

    def test_a_merge_recorded_on_main_whose_decider_died_is_honoured_once_after_a_restart(self):
        for before_follow in (False, True):
            with self.subTest(before_local_main_follows=before_follow):
                case = CeoMerge()
                case.setUp()
                try:
                    case.restart(before_follow)
                finally:
                    case.doCleanups()

    def restart(self, before_follow):
        self.scene("904-restart", "test -f 904-restart.txt")
        with mock.patch.dict(os.environ, self.env):
            progress = ceo.stall_snapshot(self.repo)[self.slug]["last_progress"]
        stall = dict(slug=self.slug, since=ceo.now("microseconds"), last_progress=progress, state="fails", last_log="")
        folder = self.repo / ".ceo" / "decisions" / decisions.identity(stall)
        folder.mkdir(parents=True)
        ceo.write_json(folder / "stall.json", stall)
        # The real decider dies after publishing, before local follow or before applying the override.
        crash = '''import os, sys
from pathlib import Path
import ceo, ceo_decisions
from test_ceo import kernel_patch
record = ceo.record_on_main
def recorded(*args, **kw):
    result = record(*args, **kw)
    os._exit(23)
if sys.argv[3] == "before-follow":
    kernel_patch("follow", lambda *args, **kw: os._exit(23)).start()
else:
    kernel_patch("record_on_main", recorded).start()
ceo_decisions.run(Path(sys.argv[1]), sys.argv[2], 30)
'''
        died = subprocess.run([sys.executable, "-c", crash, str(self.repo), folder.name,
                               "before-follow" if before_follow else "after-record"], cwd=KERNEL,
                              env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(died.returncode, 23, died.stdout + died.stderr)
        self.assertEqual([one["decision"] for one in self.decided()], ["merge"])
        self.assertEqual(len(self.asked()), 1)
        self.assertEqual(bool(ceo.blob(self.repo, "main", "decisions.md")), not before_follow)
        self.assertFalse((folder / "applied.json").exists())
        self.assertNotIn("ceo_merge", self.read(self.slug))
        self.assertEqual(self.door_tests(), 0)
        # No old stall file survives either: watch_stalls sees a fresh stop before dispatch replays.
        self.assertFalse((self.repo / ".ceo" / "stalls" / f"{self.slug}.json").exists())
        self.tick_while(lambda: self.settled(self.slug), "the recovered decision landed the run")
        for _ in range(3):
            self.tick()
        result, entries = self.read(self.slug), self.decided()
        self.assertTrue((folder / "applied.json").exists())
        self.assertEqual(result["ceo_merge"]["decision"], entries[0]["id"])
        self.assertEqual((len(entries), len(self.asked()), self.door_tests(), len(self.merge_events())), (1, 1, 1, 1))
        self.assertTrue(self.on_main(result["head"]) and self.on_main(result["merged"]))
        self.assertEqual(self.server()[0]["state"], "MERGED")
        self.assertEqual(len(self.marks.read_text().split()), 1)
        self.assertFalse(self.waiting.exists())
