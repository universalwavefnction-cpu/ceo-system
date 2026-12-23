"""A dependent piece starts at its parent's yes, on its parent's head, and rides right behind it (orders/579): the scenes
test_parent_reading builds on, and the review's count of a dependent's own change; the start rule, the merge lane, the
stall rule and the next round of a dependent whose parent's work will not land are tested there."""
import contextlib, hashlib, io, json, os, re, shlex, shutil, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

import ceo
import test_door
from test_ceo import order_text
from test_sweep import age
from test_tick import CEO, TickCase

MODES = '''
elif mode == "lines":  # a worker that merges each commit args[1:] names, then commits its own file of args[0] lines
    for commit in args[1:]:
        subprocess.run(["git", "merge", "-q", "--no-edit", commit], check=True)
    name = os.path.basename(os.getcwd()) + ".txt"
    open(name, "w").write("".join(f"{name} {i}\\n" for i in range(int(args[0]))))
    subprocess.run(["git", "add", name], check=True)
    subprocess.run(["git", "commit", "-qm", "lines"], check=True)
elif mode == "keep":  # a reviewer that keeps the brief it was given in args[0] and finds nothing
    open(args[0], "wb").write(brief)
    answer()
'''

def yes(case, slug):
    """The CEO's merge decision on slug's run, as ceo_decisions.apply() records it; its head."""
    head = case.read(slug)["head"]
    ceo.note(case.repo, slug, ceo_merge={"decision": hashlib.sha256(slug.encode()).hexdigest(), "head": head,
                                         "time": ceo.now()})
    return head

class Depot(test_door.DoorCase):
    """test_door's scene (a bare origin, the fake gh, the stub worker and reviewer) with a stand-in gate.sh that writes,
    for each run of the check, the pieces that check adds to main (its files 9nn-x.txt) as one line of held."""
    def setUp(self):
        super().setUp()
        self.stub.write_text(test_door.STUB + MODES)
        self.held = self.tmp / "held"
        held = shlex.quote(str(self.held))
        self.gate(f"git diff --name-only origin/main HEAD -- '[0-9]*.txt' | sed 's/[.]txt$//' | tr '\\n' ' ' >> {held}\n"
                  f"echo >> {held}")

    def built(self, slug, worker, done_when=None, carries=None):
        """slug filed, built by worker (a stub mode and its words) and reviewed clean; with carries, a run's slug, its
        run recorded as built on that run's head. Its head."""
        self.commit_order(f"{slug}.md", order_text(done_when or f"test -f {slug}.txt", title=f"Piece {slug}"))
        run = self.ceo("run", f"orders/{slug}.md", "--worker", self.model(*worker))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        if carries:
            ceo.note(self.repo, slug, carries={"order": self.read(carries)["order"], "slug": carries, "head": self.read(carries)["head"]})
        self.ceo("review", f"orders/{slug}.md", "--reviewer", self.model("clean"))
        self.assertEqual(self.read(slug, "review.json").get("verdict"), "survives", slug)
        return self.read(slug)["head"]

    def checked(self):
        """Each run of the check so far: the set of pieces it held."""
        return [set(line.split()) for line in self.held.read_text().splitlines()] if self.held.exists() else []

    def states(self):
        return {pr["head"].removeprefix("order/"): pr["state"] for pr in self.server()}

    def doors(self, most):
        said = ""
        for _ in range(most):
            door = self.door()
            said += f"\n-- door exited {door.returncode}\n{door.stdout}{door.stderr}"
        return said[-4000:]

    def landed(self, path):
        return bool(self.on_origin(f"refs/heads/main:{path}"))


class StartsAtYes(TickCase):
    def setUp(self):
        super().setUp()
        self.stub.write_text(test_door.STUB + MODES)
        (self.repo / "plans").mkdir()
        for slug in ("001-a", "002-b", "003-c"):
            (self.repo / "orders" / f"{slug}.md").write_text(order_text(f"test -f {slug}.txt", title=f"Piece {slug}"))
        (self.repo / "plans" / "depot.md").write_text("# Depot\nat once 3\n- orders/001-a.md — A.\n"
                                                      "- orders/002-b.md after 001 — B.\n- orders/003-c.md after 001, 002 — C.\n")
        self.git("add", "orders", "plans")
        self.git("commit", "-qm", "the plan")
        self.work = ("--worker", self.model("own"), "--reviewer", self.model("clean"))

    def started(self):
        return [line for line in self.tick(*self.work).splitlines() if "started the run" in line]

    def made(self, slug, record="result.json"):
        self.wait_for((self.run_dir(slug) / record).exists, f"{slug}'s {record}", timeout=600)

    def plans(self):
        return [line for line in (self.repo / "STATUS.md").read_text().splitlines() if line.startswith("  - `orders/")]


class KeepsItsParent(Depot):
    """A parent, 981-a, built and holding the CEO's yes, and its dependent 982-b filed: self.cmd runs it carrying 981-a."""
    def setUp(self):
        super().setUp()
        ps = self.tmp / "agent" / "ps"  # synchronous workers: no host process to find, in a sandbox that cannot list them
        ps.write_text("#!/bin/sh\nexit 0\n")
        ps.chmod(0o755)
        self.parent = self.built("981-a", ("own",))
        yes(self, "981-a")
        self.commit_order("982-b.md", order_text("test -f 982-b.txt"))
        self.cmd = ("run", "orders/982-b.md", "--carries", "981-a", "--worker")


class CountsTheChange(TickCase):
    def test_a_dependents_review_counts_and_reads_only_its_change_since_its_parents_head(self):
        self.stub.write_text(test_door.STUB + MODES)
        for slug in ("001-a", "002-b"):
            self.commit_order(f"{slug}.md", order_text(f"test -f {slug}.txt", title=f"Piece {slug}"))
        run = self.ceo("run", "orders/001-a.md", "--worker", self.model("lines", "250"))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        head = self.read("001-a")["head"]
        run = self.ceo("run", "orders/002-b.md", "--worker", self.model("lines", "100", head))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        ceo.note(self.repo, "002-b", carries={"slug": "001-a", "head": head})
        brief = self.tmp / "brief"
        self.ceo("review", "orders/002-b.md", "--reviewer", self.model("keep", str(brief)))
        review = self.read("002-b", "review.json")
        self.assertEqual(review["verdict"], "survives", f"its 100 lines were counted with its parent's 250: {review.get('reason')}")
        self.assertIn(head, brief.read_text(), "the reviewer's brief does not name the parent's head its change starts from")


class SentBack(Depot):
    def scene(self):
        (self.repo / "plans").mkdir()
        (self.repo / "plans" / "depot.md").write_text("# Depot\nat once 2\n- orders/981-a.md — A.\n- orders/982-b.md after 981 — B.\n")
        self.commit_all("the plan")
        a = self.built("981-a", ("own",))
        yes(self, "981-a")
        self.built("982-b", ("lines", "1", a), carries="981-a")
        said = self.idle_tick()
        self.assertEqual(self.rounds(), [], f"982-b was filed again while its parent held the CEO's yes{said}")

    def rounds(self):
        listed = self.git("--git-dir", str(self.origin), "ls-tree", "--name-only", "main", "orders/").split()
        return [path for path in listed if path.startswith("orders/982-") and path != "orders/982-b.md"]


class AfterARedCheck(SentBack):
    def test_a_dependent_whose_parent_waits_for_the_ceo_after_a_red_check_is_not_built_again(self):
        self.scene()
        merge = self.read("981-a")["ceo_merge"]
        ceo.note(self.repo, "981-a", ceo_merge={**merge, "tried": ceo.now(), "outcome": "its done-when exited 1"},
                 attention="its done-when exited 1")
        said = self.idle_tick()
        self.assertEqual(self.rounds(), [], f"982-b was filed again while its parent may still land its work{said}")


# A git before the scene's own. Armed (its arm file holds what to do), it acts once on a fetch of origin's main as the
# tick and main_fetched() fetch it, by the tick ("tick") or by a run ("run"), as ps names the process that called it:
# the real door first, once the scene lets go of the door's lock, or a command after the fetch.
WRAPPER = '#!/bin/sh\ncase " $* " in *" fetch -q origin +refs/heads/main:refs/remotes/origin/main "*)\n    [ -e {arm} ] && exec {hook} "$@";;\nesac\nexec {next} "$@"\n'
HOOK = r'''
import fcntl, json, os, re, subprocess, sys, time
ARM, NEXT, PS, REPO, KERNEL, LOG = sys.argv[1:7]
args = sys.argv[7:]
mine = False
try:
    said = json.loads(open(ARM).read())
    caller = subprocess.run([PS, "-o", "args=", "-p", str(os.getppid())], capture_output=True, text=True).stdout
    if re.search(rf"ceo\.py {said['by']}\b", caller):
        os.rename(ARM, ARM + ".taken")  # once: a second taker finds it gone
        mine = True
except (OSError, ValueError):
    pass
if mine and said.get("door"):
    lock = os.path.join(REPO, ".ceo", "locks", "door.lock")
    for _ in range(1200):
        fd = os.open(lock, os.O_RDWR | os.O_CREAT)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            time.sleep(0.05)
        finally:
            os.close(fd)
    with open(LOG, "ab") as log:
        subprocess.run([sys.executable, KERNEL, "door"], cwd=REPO, stdout=log, stderr=log)
code = subprocess.run([NEXT, *args]).returncode
if mine and said.get("after"):
    subprocess.run(said["after"], capture_output=True)
sys.exit(code)
'''
ROUND_2 = "\n\nROUND: 2\nREPLACES: orders/{}.md\n\n## Goal"


class Scratch:
    """Git discovery kept inside each fixture's scratch folder, for the kernel's processes and for this one's calls."""
    def setUp(self):
        top = patch.dict(os.environ, GIT_CEILING_DIRECTORIES=str(Path(tempfile.gettempdir()).resolve()))
        top.start()
        self.addCleanup(top.stop)
        super().setUp()
        self.env["GIT_CEILING_DIRECTORIES"] = str(self.tmp)
        inside = patch.dict(os.environ, self.env, clear=True)
        inside.start()
        self.addCleanup(inside.stop)

    def quietly(self, call, *args):
        """call(*args) in this process, what it prints kept off the terminal."""
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return call(*args)


class Scene(Scratch, Depot):
    """A real origin, the door, the tick, and a git that can act once on a fetch of origin's main."""
    def setUp(self):
        super().setUp()
        hooks, self.arm, self.door_log = self.tmp / "hooks", self.tmp / "arm", self.tmp / "door-on-fetch.log"
        hooks.mkdir()
        (hooks / "hook.py").write_text(HOOK)
        fake, word = self.tmp / "fakebin" / "git", shlex.quote
        hook = shlex.join([sys.executable, str(hooks / "hook.py"), str(self.arm), str(fake), shutil.which("ps") or "ps",
                           str(self.repo), str(CEO), str(self.door_log)])
        (hooks / "git").write_text(WRAPPER.format(arm=word(str(self.arm)), hook=hook, next=word(str(fake))))
        (hooks / "git").chmod(0o755)
        self.env["PATH"] = os.environ["PATH"] = f"{hooks}{os.pathsep}{self.env['PATH']}"

    def armed(self, by, door=False, after=None):
        self.arm.write_text(json.dumps({"by": by, "door": door, "after": after}))

    def fired(self):
        return Path(f"{self.arm}.taken").exists()

    def decided(self, idle=False):
        """One pass of the real tick, starting no door of its own while the scene holds the door's lock; then every
        run it started has ended. What it said."""
        door = ceo.claim(self.repo / ".ceo" / "locks" / "door.lock")
        try:
            said = self.idle_tick() if idle else self.tick("--worker", self.model("own"), "--reviewer", self.model("clean"))
        finally:
            os.close(door)
        held = lambda: [one for one in [*self.repo.glob(".ceo/plan-starts/*"), *self.repo.glob(".ceo/locks/*.run")] if ceo.held(one)]
        self.wait_for(lambda: not held(), f"the runs the tick started ended: {held()}", timeout=300)
        return said

    def owner(self, files, push=True):
        """The owner's own clone of origin, files committed there; pushed, or the push to make."""
        clone = self.tmp / "owner"
        if clone.exists():
            self.git("-C", str(clone), "pull", "-q", "--ff-only", "origin", "main")
        else:
            self.git("clone", "-q", str(self.origin), str(clone))
        for path, text in files.items():
            (clone / path).write_text(text)
        self.git("-C", str(clone), "add", *files)
        self.git("-C", str(clone), "commit", "-qm", "the owner's change")
        command = ["git", "-C", str(clone), "push", "-q", "origin", "main"]
        if push:
            self.git(*command[1:])
        return command

    def swept(self, slug):
        """slug's merged run swept: main here holds its merge, and all it left is two days old."""
        self.git("pull", "-q", "--ff-only", "origin", "main")
        for path in self.repo.glob(f".ceo/*/{slug}*"):
            age(path)
        swept = self.ceo("sweep")
        self.assertFalse(self.run_dir(slug).exists(), swept.stdout + swept.stderr)

    def rounds(self, number="982"):
        listed = self.git("--git-dir", str(self.origin), "ls-tree", "--name-only", "main", "orders/").split()
        return [path for path in listed if re.fullmatch(rf"orders/{number}-round-[0-9]+\.md", path)]

    def first_round(self, number):
        return order_text(f"test -f {number}-round-2.txt", title=f"Piece {number}, again").replace(
            "\n\n## Goal", ROUND_2.format(f"{number}-a"), 1)

    def parent_and_dependent(self):
        """981-a built, reviewed and holding the CEO's yes; 982-b filed after it in one plan; main as the decision read it."""
        (self.repo / "plans").mkdir()
        (self.repo / "plans" / "depot.md").write_text("# Depot\nat once 2\n- orders/981-a.md — A.\n- orders/982-b.md after 981 — B.\n")
        (self.repo / "orders" / "982-b.md").write_text(order_text("test -f 982-b.txt", title="Piece 982-b"))
        self.parent = self.built("981-a", ("own",), done_when="test -f 981-a.txt && test ! -f moved.txt")
        yes(self, "981-a")
        self.source = self.git("rev-parse", "origin/main")
        self.carry = {"order": "orders/981-a.md", "slug": "981-a", "head": self.parent}


class StartsAtReview(Scene):
    """A dependent starts on a parent whose surviving review the merge door accepts, with no ceo_merge (bug 272)."""
    def reviewed_parent_and_dependent(self):
        (self.repo / "plans").mkdir()
        (self.repo / "plans" / "depot.md").write_text("# Depot\nat once 2\n- orders/981-a.md — A.\n- orders/982-b.md after 981 — B.\n")
        (self.repo / "orders" / "982-b.md").write_text(order_text("test -f 981-a.txt && test -f 982-b.txt", title="Piece 982-b"))
        self.parent = self.built("981-a", ("own",), done_when="test -f 981-a.txt && test ! -f moved.txt")
        self.source = self.git("rev-parse", "origin/main")
        self.carry = {"order": "orders/981-a.md", "slug": "981-a", "head": self.parent}

    def test_a_dependent_starts_on_an_accepted_review_without_ceo_merge_and_rides_behind_it(self):
        self.reviewed_parent_and_dependent()
        self.assertFalse(self.read("981-a").get("ceo_merge"))
        said = self.decided()
        self.assertIn("ceo: started the run of orders/982-b.md", said, said)
        child = self.read("982-b")
        self.assertEqual(child["state"], "done", child.get("reason"))
        self.assertEqual(child.get("carries"), self.carry)
        self.assertEqual(ceo.read_json(self.repo / ".ceo/locks/982-b.json")["base"], self.parent)
        self.ceo("review", "orders/982-b.md", "--reviewer", self.model("clean"))
        said = self.doors(1)
        self.assertEqual(self.checked(), [{"981-a", "982-b"}], said)
        self.assertEqual(self.states(), {"981-a": "MERGED", "982-b": "MERGED"}, said)

    def test_a_surviving_review_held_by_attention_missing_pr_or_door_failure_does_not_start_its_dependent(self):
        self.reviewed_parent_and_dependent()
        for label, fields in (("attention", {"attention": "it conflicts with main in a.py"}),
                              ("missing pr", {"pr": None}),
                              ("first door failure", {"door_failures": [{"what": "./gate.sh", "exit": 1, "joined": self.parent}]})):
            with self.subTest(case=label):
                saved = (self.run_dir("981-a") / "result.json").read_bytes()
                try:
                    ceo.note(self.repo, "981-a", **fields)
                    decision = ceo.decide_plans(ceo.plan_snapshot(self.repo, self.source))
                    self.assertNotIn("orders/982-b.md", decision["start"], decision["states"])
                    self.assertEqual(decision["states"]["plans/depot.md", "orders/982-b.md"], "waiting for 981")
                    self.assertEqual(ceo.parent_reading(self.repo)("orders/981-a.md"), ("open", None))
                    run = self.ceo("run", "orders/982-b.md", "--worker", self.model("own"),
                                   "--source", self.source, "--carries", "981-a")
                    self.assertNotEqual(run.returncode, 0, run.stdout)
                    self.assertFalse((self.repo / ".ceo/wt/982-b").exists(), run.stdout + run.stderr)
                finally:
                    (self.run_dir("981-a") / "result.json").write_bytes(saved)

    def test_a_first_door_failure_on_a_surviving_review_stops_a_dependent_starting_during_refresh(self):
        self.reviewed_parent_and_dependent()
        (self.repo / "moved.txt").write_text("main moved: the parent's done-when fails on the joined commit\n")
        self.commit_all("main moves")
        self.armed("run", door=True)
        said = self.decided()
        door = self.door_log.read_text() if self.door_log.exists() else ""
        self.assertIn("ceo: started the run of orders/982-b.md", said, "the tick did not start on the surviving review")
        self.assertTrue(self.fired() and self.read("981-a").get("door_failures"), door)
        self.assertFalse((self.repo / ".ceo/wt/982-b").exists(), "the run made a worktree after the parent failed at the door")
        self.assertFalse(self.run_dir("982-b").exists(), "the run recorded a start after the parent failed at the door")


if __name__ == "__main__":
    unittest.main()
