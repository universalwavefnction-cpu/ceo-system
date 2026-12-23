"""A run that carries an unmerged parent's head gets CEO_ORDER_BASE set to that head in its dry run, pre-worker
check, worker, completion check, recovery and review replay, until the parent lands on main (bug 278)."""
import json
import os
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path

import ceo
import ceo_scope
import ceo_train
import ceo_workspace
import test_depot
import test_door
from test_ceo import order_text

EXTRA_MODES = r'''
elif mode == "own-record":  # record CEO_ORDER_BASE to args[0], then commit its own file (and extra files args[1:])
    open(args[0], "a").write(f"worker {os.environ.get('CEO_ORDER_BASE', 'UNSET')}\n")
    names = [os.path.basename(os.getcwd()) + ".txt", *args[1:]]
    for name in names:
        open(name, "w").write(name + "\n")
    subprocess.run(["git", "add", *names], check=True)
    subprocess.run(["git", "commit", "-qm", "own"], check=True)
elif mode == "edit":  # commit args[0] with content args[1], plus optional own file when args[2:] says "own"
    names = [args[0]]
    open(args[0], "w").write(args[1] + "\n")
    if len(args) > 2:
        own = os.path.basename(os.getcwd()) + ".txt"
        open(own, "w").write(own + "\n")
        names.append(own)
    subprocess.run(["git", "add", *names], check=True)
    subprocess.run(["git", "commit", "-qm", "edit"], check=True)
elif mode == "merge-edit":  # merge args[0], write args[1] with args[2]
    subprocess.run(["git", "merge", "-q", "--no-edit", args[0]], check=True)
    open(args[1], "w").write(args[2] + "\n")
    subprocess.run(["git", "add", args[1]], check=True)
    subprocess.run(["git", "commit", "-qm", "merge-edit"], check=True)
elif mode == "review-check":  # record CEO_ORDER_BASE to args[0], then file a finding with command from file args[1]
    open(args[0], "a").write(f"review {os.environ.get('CEO_ORDER_BASE', 'UNSET')}\n")
    cmd = open(args[1]).read()
    answer(("path check", cmd))
'''


def path_check(slug, log=None):
    """The usual path check: CEO_ORDER_BASE if set, else newest merge-base with origin/main or main."""
    record = f'printf "check %s\\n" "${{CEO_ORDER_BASE-UNSET}}" >> {shlex.quote(str(log))}\n' if log else ""
    return record + f'''BASE=
for ref in refs/remotes/origin/main refs/heads/main; do
  b=$(git merge-base HEAD "$ref" 2>/dev/null) || continue
  if [ -z "$BASE" ] || git merge-base --is-ancestor "$BASE" "$b"; then BASE=$b; fi
done
BASE="${{CEO_ORDER_BASE:-$BASE}}"
changed=$(git diff --name-only "$BASE" HEAD) || {{ echo "no base to measure from"; exit 3; }}
for path in $changed; do
  [ "$path" = {slug}.txt ] || {{ echo "changed outside the order's paths: $path"; exit 1; }}
done
test -f {slug}.txt || {{ echo "{slug}.txt is not built"; exit 1; }}'''


class CarriedBaseUnit(unittest.TestCase):
    """Direct checks of ceo_scope.carried_base() and ceo_scope.carried_env()."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="carried-base-unit-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        env = {**os.environ, "HOME": str(self.root), "TMPDIR": str(self.root),
               "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
               "GIT_AUTHOR_NAME": "Unit", "GIT_AUTHOR_EMAIL": "unit@example.invalid",
               "GIT_COMMITTER_NAME": "Unit", "GIT_COMMITTER_EMAIL": "unit@example.invalid"}
        self.env = env
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        (self.repo / "base.txt").write_text("base\n")
        self.git("add", "base.txt")
        self.git("commit", "-qm", "base")
        self.main0 = self.git("rev-parse", "HEAD")
        self.git("checkout", "-qb", "parent")
        (self.repo / "parent.txt").write_text("parent\n")
        self.git("add", "parent.txt")
        self.git("commit", "-qm", "parent")
        self.parent = self.git("rev-parse", "HEAD")
        self.git("checkout", "-qb", "child")
        (self.repo / "child.txt").write_text("child\n")
        self.git("add", "child.txt")
        self.git("commit", "-qm", "child")
        self.child = self.git("rev-parse", "HEAD")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, env=self.env, check=True,
                              capture_output=True, text=True).stdout.strip()

    def test_carried_base_validates_commit_ancestry_and_drops_once_on_main(self):
        self.assertEqual(ceo_scope.carried_base(self.repo, {"head": self.parent}), self.parent)
        self.assertEqual(ceo_scope.carried_base(self.repo, self.parent[:8].upper()), self.parent)
        for bad in (None, {}, {"head": ""}, {"head": None}, {"head": 7}, "--all", "main", "0" * 40, "zzz"):
            with self.subTest(bad=bad):
                self.assertIsNone(ceo_scope.carried_base(self.repo, bad))
        # A sibling commit not in HEAD's ancestry is never used.
        self.git("checkout", "-qb", "other", self.main0)
        (self.repo / "other.txt").write_text("other\n")
        self.git("add", "other.txt")
        self.git("commit", "-qm", "other")
        other = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "child")
        self.assertIsNone(ceo_scope.carried_base(self.repo, other))
        # carried_env sets CEO_ORDER_BASE while unmerged, and strips any stale value when none applies.
        got = ceo_scope.carried_env(self.repo, self.parent, {"ORD": "1", "CEO_ORDER_BASE": "stale"})
        self.assertEqual(got, {"ORD": "1", "CEO_ORDER_BASE": self.parent})
        stripped = ceo_scope.carried_env(self.repo, None, {"ORD": "1", "CEO_ORDER_BASE": "stale"})
        self.assertEqual(stripped, {"ORD": "1"})
        # Once the parent lands on local main (no origin), carried_base returns None and strips CEO_ORDER_BASE.
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-edit", "parent")
        self.git("checkout", "-q", "child")
        self.assertIsNone(ceo_scope.carried_base(self.repo, self.parent))
        self.assertEqual(ceo_scope.carried_env(self.repo, self.parent, {"ORD": "1", "CEO_ORDER_BASE": "stale"}),
                         {"ORD": "1"})


class CarriedBase(test_depot.Scene):
    def setUp(self):
        super().setUp()
        self.stub.write_text(test_door.STUB + test_depot.MODES + EXTRA_MODES)

    def test_carrying_run_uses_parent_head_through_dry_run_worker_completion_review_and_door(self):
        parent_log, child_log = self.tmp / "parent-env.log", self.tmp / "child-env.log"
        outer = {**self.env, "CEO_ORDER_BASE": "0" * 40}
        self.commit_order("981-a.md", order_text(path_check("981-a", parent_log), title="Parent 981-a"))
        run_a = self.ceo("run", "orders/981-a.md", "--worker", self.model("own-record", str(parent_log)), env=outer)
        self.assertEqual(run_a.returncode, 0, run_a.stdout + run_a.stderr)
        self.assertEqual(parent_log.read_text().splitlines(),
                         ["check UNSET", "worker UNSET", "check UNSET"])
        self.ceo("review", "orders/981-a.md", "--reviewer", self.model("clean"), env=outer)
        self.assertEqual(self.read("981-a", "review.json").get("verdict"), "survives")
        parent_head = self.read("981-a")["head"]

        child_check = path_check("982-b", child_log)
        self.commit_order("982-b.md", order_text(child_check, title="Child 982-b"))
        run_b = self.ceo("run", "orders/982-b.md", "--carries", "981-a",
                         "--worker", self.model("own-record", str(child_log)), env=outer)
        self.assertEqual(run_b.returncode, 0, run_b.stdout + run_b.stderr)
        child = self.read("982-b")
        self.assertEqual((child["state"], child["done_when_exit"]), ("done", 0), child)
        self.assertEqual(child["dry_run"]["exit_code"], 1)
        self.assertEqual(child["dry_run"]["output"].strip(), "982-b.txt is not built")
        self.assertEqual(child_log.read_text().splitlines(),
                         [f"check {parent_head}", f"worker {parent_head}", f"check {parent_head}"])

        # Review (both reviewer and replay_box finding replay) also sees CEO_ORDER_BASE == parent_head.
        cmd_file = self.tmp / "finding-cmd.sh"
        cmd_file.write_text(path_check("982-b"))
        rev_log = self.tmp / "review-env.log"
        rev = self.ceo("review", "orders/982-b.md",
                       "--reviewer", self.model("review-check", str(rev_log), str(cmd_file)), env=outer)
        self.assertEqual(rev.returncode, 0, rev.stdout + rev.stderr)
        review = self.read("982-b", "review.json")
        self.assertEqual(review["verdict"], "survives", review)
        self.assertEqual(review["findings"][0]["exit"], 0, review)
        self.assertEqual(rev_log.read_text().splitlines(), [f"review {parent_head}"])

        # The merge door still sets its own CEO_ORDER_BASE and merges both together.
        said = self.doors(1)
        self.assertEqual(self.checked(), [{"981-a", "982-b"}], said)
        self.assertEqual(self.states(), {"981-a": "MERGED", "982-b": "MERGED"}, said)

    def test_carrying_run_still_fails_on_its_own_extra_file_in_completion_and_review_replay(self):
        parent_head = self.built("981-a", ("own",), done_when=path_check("981-a"))
        self.commit_order("982-b.md", order_text(path_check("982-b"), title="Child 982-b"))
        extra_log = self.tmp / "extra-env.log"
        run = self.ceo("run", "orders/982-b.md", "--carries", "981-a",
                       "--worker", self.model("own-record", str(extra_log), "extra.txt"))
        self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
        child = self.read("982-b")
        self.assertEqual((child["state"], child["done_when_exit"]), ("failed", 1), child)
        self.assertIn("changed outside the order's paths: extra.txt", child["done_when_runs"][-1]["output"])
        self.assertNotIn("981-a.txt", child["done_when_runs"][-1]["output"])

        # Replaying the path check in review on a commit that really added extra.txt reproduces the failure.
        ceo.note(self.repo, "982-b", state="done", done_when_exit=0, reason="")
        cmd_file, rev_log = self.tmp / "extra-cmd.sh", self.tmp / "extra-rev.log"
        cmd_file.write_text(path_check("982-b"))
        self.ceo("review", "orders/982-b.md", "--reviewer", self.model("review-check", str(rev_log), str(cmd_file)))
        review = self.read("982-b", "review.json")
        self.assertEqual(review["verdict"], "fails", review)
        self.assertEqual(review["findings"][0]["exit"], 1, review)
        self.assertEqual(rev_log.read_text().splitlines(), [f"review {parent_head}"])

    def test_recovery_resumed_and_replace_round_with_scoped_finding_use_carried_base(self):
        (self.repo / "keep.py").write_text("x = 0\n")
        self.commit_all("add keep.py")
        parent_head = self.built("981-a", ("edit", "keep.py", "x = 1", "own"),
                                 done_when="test -f 981-a.txt")

        # 1. Cut-off recovery (settle -> completion_checks with carries=meta.get("carries")).
        self.commit_order("982-b.md", order_text(path_check("982-b"), title="Child 982-b"))
        run = self.ceo("run", "orders/982-b.md", "--carries", "981-a", "--worker", self.model("own"))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        (self.run_dir("982-b") / "result.json").unlink()
        self.idle_tick()
        recovered = self.read("982-b")
        self.assertTrue(recovered.get("recovered"), recovered)
        self.assertEqual((recovered["state"], recovered["done_when_exit"]), ("done", 0), recovered)

        # 2. Resumed run from a cut-off partial branch uses carried base in its pre-worker else-branch check.
        self.commit_order("983-c.md", order_text(path_check("983-c"), title="Child 983-c"))
        self.assertEqual(self.ceo("run", "orders/983-c.md", "--carries", "981-a",
                                  "--worker", self.model("same")).returncode, 1)
        (self.run_dir("983-c") / "result.json").unlink()
        self.idle_tick()
        resumed = self.ceo("run", "orders/983-c.md", "--carries", "981-a",
                           "--worker", self.model("merge-edit", parent_head, "shared.txt", "ignore"))
        self.assertNotEqual(resumed.returncode, 0)
        log_text = (self.run_dir("983-c") / "worker.log").read_text()
        self.assertIn("changed outside the order's paths: shared.txt", log_text)
        self.assertNotIn("changed outside the order's paths: 981-a.txt", log_text)

        # 3. REPLACES round carrying unmerged 981-a with a scoped HEAD^ finding on keep.py (which 981-a edited).
        self.commit_order("984-d.md", order_text("test -f 984-d.txt", title="Child 984-d"))
        run1 = self.ceo("run", "orders/984-d.md", "--carries", "981-a",
                        "--worker", self.model("edit", "keep.py", "x = 2", "own"))
        self.assertEqual(run1.returncode, 0, run1.stdout + run1.stderr)
        head1 = self.read("984-d")["head"]
        finding = {"claim": "keep.py changed.", "command": "git diff --exit-code HEAD^ HEAD -- keep.py", "counts": True}
        fills = {"title": "Child 984-d", "number": "984", "round": "2", "order": "orders/984-d.md",
                 "first": "orders/984-d.md", "head": head1, "door": ""}
        round2 = ceo_train.fix_text(self.repo, self.main(), "routines/fix.md", fills, [finding], "",
                                    path_check("984-d") + "\n")
        self.commit_order("984-round-2.md", round2)
        run2 = self.ceo("run", "orders/984-round-2.md", "--carries", "981-a",
                        "--worker", self.model("merge-edit", head1, "keep.py", "x = 1"))
        self.assertEqual(run2.returncode, 0, run2.stdout + run2.stderr)
        res2 = self.read("984-round-2")
        self.assertEqual((res2["state"], res2["done_when_exit"]), ("done", 0), res2)

    def test_once_parent_lands_on_main_ceo_order_base_is_unset_in_checks_and_review(self):
        parent_head = self.built("981-a", ("own",), done_when=path_check("981-a"))
        self.commit_order("982-b.md", order_text(path_check("982-b"), title="Child 982-b"))
        run = self.ceo("run", "orders/982-b.md", "--carries", "981-a", "--worker", self.model("own"))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

        # Parent lands on origin/main, then another commit adds later.txt on origin/main, and child joins origin/main.
        said = self.doors(1)
        self.assertEqual(self.states().get("981-a"), "MERGED", said)
        self.owner({"later.txt": "later on main\n"})
        self.git("fetch", "-q", "origin", "main")
        wt = self.repo / ".ceo" / "wt" / "982-b"
        self.git("-C", str(wt), "merge", "-q", "--no-edit", "refs/remotes/origin/main")
        joined_head = self.git("-C", str(wt), "rev-parse", "HEAD")
        ceo.note(self.repo, "982-b", head=joined_head)

        # Now parent_head is on origin/main: carried_base is None, CEO_ORDER_BASE is unset, and checks pass
        # measuring from the joined origin/main (not stale parent_head, which would falsely blame later.txt).
        self.assertIsNone(ceo_scope.carried_base(wt, self.read("982-b")["carries"]))
        check_log = self.tmp / "landed-check.log"
        record = {"carries": self.read("982-b")["carries"]}
        with open(self.tmp / "landed.log", "w+b", buffering=0) as log:
            ceo_workspace.completion_checks(self.repo, path_check("982-b", check_log), [(wt, log, record)], 60, [])
        self.assertEqual(record["done_when_exit"], 0, record)
        self.assertEqual(check_log.read_text().splitlines(), ["check UNSET"])

        # Review and its finding replay also leave CEO_ORDER_BASE unset and measure from origin/main cleanly.
        cmd_file, rev_log = self.tmp / "landed-cmd.sh", self.tmp / "landed-rev.log"
        cmd_file.write_text('test -z "${CEO_ORDER_BASE+x}" || { echo "unexpected CEO_ORDER_BASE=$CEO_ORDER_BASE"; exit 1; }\n'
                            + path_check("982-b"))
        rev = self.ceo("review", "orders/982-b.md",
                       "--reviewer", self.model("review-check", str(rev_log), str(cmd_file)))
        self.assertEqual(rev.returncode, 0, rev.stdout + rev.stderr)
        review = self.read("982-b", "review.json")
        self.assertEqual(review["verdict"], "survives", review)
        self.assertEqual(review["findings"][0]["exit"], 0, review)
        self.assertEqual(rev_log.read_text().splitlines(), ["review UNSET"])
        self.assertNotEqual(parent_head, joined_head)


if __name__ == "__main__":
    unittest.main()
