"""A later round's reviewer reads only the change since the review before it: real runs and reviews, models stubbed."""
import unittest

import ceo
from test_ceo import order_text
from test_tick import STUB, TickCase

MODES = '''
elif mode == "join":  # a worker that merges each commit args names, then commits a file named after its order
    for commit in args:
        subprocess.run(["git", "merge", "-q", "--no-edit", commit], check=True)
    name = os.path.basename(os.getcwd()) + ".txt"
    open(name, "w").write(name + "\\n")
    subprocess.run(["git", "add", name], check=True)
    subprocess.run(["git", "commit", "-qm", "own"], check=True)
elif mode == "range":  # a reviewer that keeps its brief in args[0], and in args[0].files what each <sha>..HEAD it names touched
    import re
    open(args[0], "wb").write(brief)
    touched = set()
    for start in re.findall(rb"([0-9a-f]{40})[.][.]HEAD", brief):
        touched |= set(subprocess.run(["git", "log", "--ancestry-path", "--format=", "--name-only", start.decode() + "..HEAD"],
                                      capture_output=True, text=True).stdout.split())
    open(args[0] + ".files", "w").write(" ".join(sorted(touched)))
    answer()
'''
EARLIER = "The review before this one read the whole work at "


class Rounds(TickCase):
    def setUp(self):
        super().setUp()
        self.stub.write_text(STUB + MODES)

    def filed(self, name, replaces=None, round_=None):
        """orders/<name>.md filed on main, done when its own file exists; with replaces, a later order of that one."""
        text = order_text(f"test -f {name}.txt", title=f"Piece {name}")
        head = "".join(f"\n{key}: {value}" for key, value in (("ROUND", round_), ("REPLACES", replaces)) if value)
        self.commit_order(f"{name}.md", text.replace("\n## Goal", f"{head}\n\n## Goal", 1) if head else text)
        return f"orders/{name}.md"

    def built(self, name, *worker):
        run = self.ceo("run", f"orders/{name}.md", "--worker", self.model(*worker))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        result = self.read(name)
        self.assertEqual(result["state"], "done", result.get("reason"))
        return result["head"]

    def reviewed(self, name, *reviewer):
        self.ceo("review", f"orders/{name}.md", "--reviewer", self.model(*reviewer))
        return self.read(name, "review.json")

    def brief(self, name):
        """The brief a "range" reviewer of name kept, its spaces and line ends as single spaces, and what the
        ranges it names touched in its copy."""
        kept = self.tmp / f"{name}.brief"
        review = self.reviewed(name, "range", str(kept))
        self.assertEqual(review["verdict"], "survives", review.get("reason"))
        return " ".join(kept.read_text().split()), set(kept.with_name(kept.name + ".files").read_text().split())

    def main_moves(self, name):
        (self.repo / name).write_text("main moved after the review\n")
        self.git("add", name)
        self.git("commit", "-qm", f"main moves: {name}")


class ReadsTheChange(Rounds):
    def test_a_later_rounds_reviewer_reads_only_the_change_since_the_review_before_it(self):
        self.filed("901-a")
        first = self.built("901-a", "join")
        self.assertEqual(self.reviewed("901-a", "doubt")["verdict"], "fails")
        self.main_moves("moved.txt")
        self.filed("901-round-2", "orders/901-a.md", 2)
        second = self.built("901-round-2", "join", first)
        brief, touched = self.brief("901-round-2")
        self.assertIn(EARLIER + first, brief, "the round-2 reviewer is not told the head the review before it read")
        self.assertEqual(touched, {"901-round-2.txt"}, f"the range named to the round-2 reviewer is not round 2's own change:\n{brief[-1500:]}")
        self.main_moves("moved-again.txt")
        self.filed("901-round-3", "orders/901-round-2.md", 3)
        self.built("901-round-3", "join", second)
        brief, touched = self.brief("901-round-3")
        self.assertIn(EARLIER + second, brief, "the round-3 reviewer is not told the head round 2's review read")
        self.assertNotIn(first, brief, "the round-3 reviewer is still sent back to round 1's head")
        self.assertEqual(touched, {"901-round-3.txt"}, f"the range named to the round-3 reviewer is not round 3's own change:\n{brief[-1500:]}")


class OnlyWithAnEarlierReading(Rounds):
    def test_a_join_after_a_surviving_review_reads_only_its_change(self):
        self.filed("902-b")
        head = self.built("902-b", "join")
        brief, _ = self.brief("902-b")
        self.assertNotIn(EARLIER, brief, "a first run's reviewer is told of a review before it")
        self.main_moves("moved.txt")
        self.filed("902-join-" + head[:7], "orders/902-b.md")
        self.built("902-join-" + head[:7], "join", head)
        brief, touched = self.brief("902-join-" + head[:7])
        self.assertIn(EARLIER + head, brief, "a join after a surviving review is not told the head that review read")
        self.assertEqual(touched, {f"902-join-{head[:7]}.txt"}, brief[-1500:])

    def test_a_review_with_no_reviewed_earlier_head_in_its_history_reads_the_whole_work(self):
        self.filed("903-c")
        head = self.built("903-c", "join")
        ceo.write_json(self.run_dir("903-c") / "review.json", {"order": "orders/903-c.md", "commit": head,
                       "verdict": "blocked", "reason": "adds 400 lines: split it", "summary": "", "findings": []})
        self.filed("903-round-2", "orders/903-c.md", 2)
        self.built("903-round-2", "join", head)
        brief, _ = self.brief("903-round-2")
        self.assertNotIn(EARLIER, brief, "a round whose earlier review was blocked unread is told of a reading")
        self.filed("904-d")
        self.built("904-d", "join")
        self.assertEqual(self.reviewed("904-d", "doubt")["verdict"], "fails")
        self.filed("904-round-2", "orders/904-d.md", 2)
        self.built("904-round-2", "join")  # rebuilt from main: round 1's head is not in its history
        brief, _ = self.brief("904-round-2")
        self.assertNotIn(EARLIER, brief, "a round that does not hold the earlier head is told to read only a change since it")


if __name__ == "__main__":
    unittest.main()
