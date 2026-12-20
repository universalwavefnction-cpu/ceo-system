"""The pull request door and the pull end to end: real git with a local bare
repository as origin, real processes, real files. Only the model is replaced, by the stub of
test_tick with a few more parts, and GitHub, by a fake gh first on PATH that keeps pull requests on
that bare repository as GitHub keeps them. One test runs the real gh on GitHub when it is logged in.
This file keeps what the door's tests share, the gate's one test and that real one; its other classes are in
test_door_ceo_merge, test_door_merge, test_door_records, test_door_retry and test_door_sparse."""
import importlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from ceo import held
from test_ceo import order_text
from test_tick import STUB, TickCase

KERNEL = Path(__file__).resolve().parent

STUB += r'''
elif mode == "own":  # a worker that commits a file named after its order
    name = os.path.basename(os.getcwd()) + ".txt"
    open(name, "w").write(name + "\n")
    subprocess.run(["git", "add", name], check=True)
    subprocess.run(["git", "commit", "-qm", "own"], check=True)
elif mode == "same":  # a worker that writes the one file every such worker writes
    open("shared.txt", "w").write(os.path.basename(os.getcwd()) + "\n")
    subprocess.run(["git", "add", "shared.txt"], check=True)
    subprocess.run(["git", "commit", "-qm", "same"], check=True)
elif mode == "many":  # a worker that commits its order's folder: 20000 uncounted Markdown files
    name = os.path.basename(os.getcwd())
    os.mkdir(name)
    for i in range(20000):
        open(f"{name}/{i}.md", "w").write(f"{i}\n")
    subprocess.run(["git", "add", name], check=True)
    subprocess.run(["git", "commit", "-qm", "many"], check=True)
elif mode == "looks":  # a reviewer that finds nothing, and writes to args[0] what orders/ holds on its disk
    open(args[0], "w").write(" ".join(sorted(os.listdir("orders"))))
    answer()
elif mode == "silent":  # a model that writes no answer
    pass
'''

# GitHub, as far as the kernel uses it, on a bare repository. It refuses what GitHub refused when
# measured on 2026-10-07: approving or requesting changes on a pull request of one's own account,
# and a merge whose head is not the commit named; a second merge of a merged one exits 0.
FAKE_GH = r'''
import fcntl, json, os, signal, subprocess, sys
ORIGIN, STATE, args = os.environ["FAKE_ORIGIN"], os.environ["FAKE_GITHUB"], sys.argv[1:]

def opt(name):
    return args[args.index(name) + 1] if name in args else None

def git(*more):
    return subprocess.run(["git", "--git-dir", ORIGIN, *more], capture_output=True, text=True)

def head(branch):
    return git("rev-parse", "-q", "--verify", "refs/heads/" + branch).stdout.strip()

def fail(message):
    print(message, file=sys.stderr)
    sys.exit(1)

def die_here(moment):  # FAKE_GH_KILL=<moment>:<mark>: the caller is killed there, once
    when, _, mark = os.environ.get("FAKE_GH_KILL", "").partition(":")
    if when == moment and not os.path.exists(mark):
        open(mark, "w").close()
        os.kill(os.getppid(), signal.SIGKILL)
        sys.exit(1)  # and nothing more happens on the server

lock = open(STATE + ".lock", "w")
fcntl.flock(lock, fcntl.LOCK_EX)  # one call at a time, as on one server
inside = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
with open(STATE + ".calls", "a") as calls:  # and the checkout gh was started in, if any
    calls.write(json.dumps({"args": args, "checkout": inside.stdout.strip()}) + "\n")
state = json.load(open(STATE)) if os.path.exists(STATE) else {"prs": []}
prs, repo, command = state["prs"], opt("-R"), args[:2]
if not repo:
    fail("no repository named with -R")
pr = prs[int(args[2]) - 1] if command[1:] and command[1] in ("view", "review", "merge") else None
if command == ["pr", "create"]:
    branch = opt("--head")
    for other in prs:
        if other["head"] == branch and other["state"] == "OPEN":
            fail('a pull request for branch "%s" into branch "main" already exists:\n'
                 "https://github.com/%s/pull/%d" % (branch, repo, other["number"]))
    if not head(branch):
        fail("no branch " + branch)
    prs.append({"number": len(prs) + 1, "head": branch, "title": opt("--title"),
                "body": opt("--body"), "state": "OPEN", "mergeCommit": None, "reviews": []})
    print("https://github.com/%s/pull/%d" % (repo, len(prs)))
elif command == ["pr", "view"]:
    known = {"state": pr["state"], "mergeCommit": pr["mergeCommit"], "number": pr["number"],
             "headRefOid": head(pr["head"]) or pr.get("merged_head"), "title": pr["title"],
             "reviews": [{"body": body, "state": "COMMENTED"} for body in pr["reviews"]]}
    late = os.environ.get("FAKE_GH_LATE")  # a merge the server shows late, once
    if late and pr["state"] == "MERGED" and not os.path.exists(late):
        open(late, "w").close()
        known.update(state="OPEN", mergeCommit=None)
    print(json.dumps({field: known[field] for field in opt("--json").split(",")}))
elif command == ["pr", "review"]:
    for flag, what in (("--approve", "approve"), ("--request-changes", "request changes on")):
        if flag in args:
            fail("failed to create review: GraphQL: Review Can not %s your own pull request "
                 "(addPullRequestReview)" % what)
    pr["reviews"].append(opt("--body"))
elif command == ["pr", "merge"] and pr["state"] == "MERGED":
    print("! Pull request %s#%d was already merged" % (repo, pr["number"]))
elif command == ["pr", "merge"]:
    if os.environ.get("FAKE_GH_BEFORE_MERGE"):
        subprocess.run(os.environ["FAKE_GH_BEFORE_MERGE"], shell=True, check=True)
    die_here("before")
    slow = os.environ.get("FAKE_GH_SLOW")  # GitHub refuses until it has judged the last push, once
    if slow and not os.path.exists(slow):
        open(slow, "w").close()
        fail("GraphQL: Pull Request is not mergeable (mergePullRequest)")
    if "--squash" not in args or head(pr["head"]) != opt("--match-head-commit"):
        fail("GraphQL: Head branch was modified. Review and try the merge again. (mergePullRequest)")
    main = head("main")
    tree = git("merge-tree", "--write-tree", main, head(pr["head"]))
    if tree.returncode:
        fail("GraphQL: Pull Request is not mergeable (mergePullRequest)")
    title = "%s (#%d)" % (pr["title"], pr["number"])
    new = git("commit-tree", tree.stdout.split()[0], "-p", main, "-m", title).stdout.strip()
    git("update-ref", "refs/heads/main", new, main)
    pr.update(state="MERGED", mergeCommit={"oid": new}, merged_head=head(pr["head"]))
    json.dump(state, open(STATE, "w"), indent=2)
    die_here("after")
else:
    fail("the fake gh does not know: " + " ".join(args))
json.dump(state, open(STATE, "w"), indent=2)
'''

# Keep Git's real atomic transaction and lease checks. This wrapper injects races or interruption
# at publication and models only GitHub noticing that a pushed PR head is reachable from main.
PUSH_EVENTS = r'''
import fcntl, json, os, signal, subprocess, sys
args = sys.argv[1:]

def die_here(moment):
    when, _, mark = os.environ.get("FAKE_GH_KILL", "").partition(":")
    if when == moment and not os.path.exists(mark):
        open(mark, "w").close()
        os.kill(os.getppid(), signal.SIGKILL)
        sys.exit(1)

if os.environ.get("FAKE_GH_BEFORE_MERGE"):
    subprocess.run(os.environ["FAKE_GH_BEFORE_MERGE"], shell=True, check=True)
die_here("before")
slow = os.environ.get("FAKE_GH_SLOW")
if slow and not os.path.exists(slow):
    open(slow, "w").close()
    sys.exit("server temporarily refuses the push")
done = subprocess.run([REAL_GIT, *args], close_fds=False)
if done.returncode:
    sys.exit(done.returncode)
origin, state_path = os.environ["FAKE_ORIGIN"], os.environ["FAKE_GITHUB"]
with open(state_path + ".lock", "w") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    state = json.load(open(state_path))
    for pr in state["prs"]:
        if pr["state"] != "OPEN":
            continue
        head = subprocess.check_output([REAL_GIT, "--git-dir", origin, "rev-parse",
                                        "refs/heads/" + pr["head"]], text=True).strip()
        reached = subprocess.run([REAL_GIT, "--git-dir", origin, "merge-base", "--is-ancestor",
                                  head, "refs/heads/main"])
        if pr["state"] == "OPEN" and reached.returncode == 0:
            pr.update(state="MERGED", mergeCommit={"oid": head}, merged_head=head)
    json.dump(state, open(state_path, "w"), indent=2)
die_here("after")
'''


class DoorCase(TickCase):
    def setUp(self):
        super().setUp()
        self.stub.write_text(STUB)
        self.origin = self.tmp / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.origin)],
                       env=self.env, check=True)
        self.git("-C", str(self.origin), "config", "maintenance.auto", "false")
        fake = self.tmp / "fakebin"
        fake.mkdir()
        (fake / "gh").write_text(f"#!{sys.executable}\n{FAKE_GH}")
        (fake / "gh").chmod(0o755)
        events, real_git = fake / "push-events.py", shutil.which("git")
        events.write_text(f"REAL_GIT = {real_git!r}\n{PUSH_EVENTS}")
        # Ordinary git calls stay cheap; race injection must not depend on --atomic being present.
        (fake / "git").write_text("#!/bin/sh\nmain= order=\nfor arg do\n"
                                  "  case $arg in *:refs/heads/main) main=1;; "
                                  "*:refs/heads/order/*) order=1;; esac\ndone\n"
                                  'if [ "$main$order" = 11 ]; then exec ' +
                                  shlex.join([sys.executable, str(events)]) + ' "$@"; fi\nexec ' +
                                  shlex.quote(real_git) + ' "$@"\n')
        (fake / "git").chmod(0o755)
        self.github = self.tmp / "github.json"
        self.env.update(PATH=f"{fake}{os.pathsep}{self.env['PATH']}", FAKE_ORIGIN=str(self.origin),
                        FAKE_GITHUB=str(self.github))
        self.marks = self.tmp / "gated"  # the commit each run of gate.sh tested, one per line
        self.git("remote", "add", "origin", str(self.origin))
        self.commit_all("start")

    def commit_all(self, message):
        """Commit everything in the owner's folder and push it, as the owner does with an order,
        after pulling what the door merged."""
        if self.main():
            self.git("pull", "-q", "--ff-only", "origin", "main")
        self.git("add", "-A")
        self.git("commit", "-qm", message)
        self.git("push", "-q", "-u", "origin", "main")

    def commit_order(self, name, text=None):
        (self.repo / "orders" / name).write_text(text or order_text("test -f built"))
        self.commit_all(f"order {name}")

    def gate(self, body=""):
        gate = self.repo / "gate.sh"
        gate.write_text(f'#!/bin/sh\ngit rev-parse HEAD >> "{self.marks}"\n{body}\n')
        gate.chmod(0o755)
        self.commit_all("gate")

    def reviewed(self, name, worker="own", reviewer="clean", done_when=None, timeout=1800):
        """Build an order and review its PR."""
        self.commit_order(f"{name}.md", order_text(done_when or f"test -f {name}.txt"))
        run = self.ceo("run", f"orders/{name}.md", "--worker", self.model(worker))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.ceo("review", f"orders/{name}.md", "--reviewer", self.model(reviewer), f"--timeout={timeout}")
        return self.read(name)

    def door(self, env=None):
        done = self.ceo("door", env=env)
        if done.returncode < 0:  # a killed door's gh holds the door's lock until it exits too
            self.wait_for(lambda: not held(self.repo / ".ceo" / "locks" / "door.lock"), "gh ended")
        return done

    def server(self):
        return json.loads(self.github.read_text())["prs"] if self.github.exists() else []

    def calls(self):
        log = Path(f"{self.github}.calls")
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def on_origin(self, ref):
        found = subprocess.run(["git", "--git-dir", str(self.origin), "rev-parse", "-q", "--verify",
                                ref], capture_output=True, text=True)
        return found.stdout.strip()

    def main(self):
        return self.on_origin("refs/heads/main")

    def moved(self, since):
        """The files origin's main changed since the commit since."""
        return self.git("--git-dir", str(self.origin), "diff", "--name-only", since, "main").split()

    def one_round(self):
        """round_cap = 1 with no decider: a failed review commits no fix round or decision on main."""
        with (self.repo / "ceo.toml").open("a") as config:
            config.write('round_cap = 1\nceo = ""\n')

    def settled(self, name):
        """Merged on the server, recorded, and cleared away."""
        return "cleared" in self.read(name)

    def tick_while(self, check, what, *args, timeout=120):
        deadline = time.monotonic() + timeout
        while not check():
            self.assertLess(time.monotonic(), deadline, f"this never happened: {what}")
            self.tick(*args)
            time.sleep(0.2)

    def folder(self):
        """What the owner sees in the folder: HEAD, branches, index, and every file outside .ceo."""
        files = {str(path.relative_to(self.repo)): path.read_bytes()
                 for path in self.repo.rglob("*") if path.is_file()
                 and not {".git", ".ceo"} & set(path.relative_to(self.repo).parts)}
        return (self.git("rev-parse", "HEAD"), self.git("symbolic-ref", "HEAD"),
                self.git("for-each-ref", "refs/heads/main"), self.git("ls-files", "-s"),
                self.git("status", "--porcelain", "-uall"), files)


# The classes that moved to files of their own answer to their old names, so `test_door.Door` still loads; dir() omits
# them, so `unittest test_door` loads each test once, from its new file.
MOVED = {
    "CeoMerge": "test_door_ceo_merge",
    "Door": "test_door_merge",
    "RecordsMoved": "test_door_records",
    "DoorRetry": "test_door_retry",
    "LostReview": "test_door_retry",
    "Sparse": "test_door_sparse",
}


def __getattr__(name):
    if name in MOVED:
        return getattr(importlib.import_module(MOVED[name]), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


class Gate(unittest.TestCase):
    def test_the_kernels_gate_does_not_fail_on_total_lines_above_code_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copy(KERNEL / "gate.sh", tmp)
            env = dict(os.environ)
            env.pop("CEO_GATE_RECORD", None)  # the door names a record of its own
            gate = lambda: subprocess.run(["./gate.sh"], cwd=tmp, env=env, capture_output=True, text=True)
            (Path(tmp) / "test_small.py").write_text(
                "import unittest\n\nclass T(unittest.TestCase):\n    def test_it(self):\n        pass\n")
            for part in ("code.py", "code_too.py", "more.py"):
                (Path(tmp) / part).write_text("x = 1\n" * 3000)
            passed = gate()
            self.assertEqual(passed.returncode, 0, passed.stdout + passed.stderr)
            (Path(tmp) / "oversize.py").write_bytes(b"#" * 32000 + b"\n")
            failed = gate()
            self.assertNotEqual(failed.returncode, 0, failed.stdout + failed.stderr)
            self.assertIn("over its cap of 32000 bytes", failed.stdout)


# The test has no next tick to put a call off to, so a gh or git in front of it and of every ceo.py it starts tries
# a call again, 10, 30 and 60 s apart, only when GitHub was out of reach on the way; whatever GitHub said is final:
# a push the remote rejected (named on stdout under --porcelain, else on stderr), and its "remote:" lines, which carry
# the remote's text (a hook's, a commit's), are not read. gh and git spell a fault in either case.
PATIENT = """#!/bin/sh
real={real}
{guard}
out=$(mktemp -d) || exec "$real" "$@"
trap 'rm -rf "$out"' EXIT
for pause in 10 30 60 0; do
    "$real" "$@" > "$out/out" 2> "$out/err"
    code=$?
    [ "$code" -ne 0 ] && [ "$pause" -ne 0 ] && ! grep -qE '{rejected}' "$out/out" "$out/err" &&
        grep -v '^remote:' "$out/err" | grep -qiE '{faults}' || break
    sleep "$pause"
done
cat "$out/out"; cat "$out/err" >&2
exit "$code"
"""
PATIENT_FAULTS = ("TLS handshake timeout|Could not resolve host|error connecting to|Failed to connect to|"
                  "Connection refused|Connection reset|HTTP2 framing layer|HTTP 50[234]|returned error: 50[234]")
PATIENT_REJECTED = r"\[(remote )?rejected\]"
PATIENT_GUARDS = {"gh": 'case $1 in auth) exec "$real" "$@";; esac',  # git's credential helper reads stdin
                  "git": 'case $1 in clone|fetch|push|ls-remote) ;; *) exec "$real" "$@";; esac'}


class RealGitHub(TickCase):
    """The door on GitHub itself, with the real gh, in one private repository of the account gh is
    logged into, ceo-kernel-door-test, made only when missing and never deleted: GitHub stopped the
    account that made one a run (9 October 2026, too many, too quickly). Each run's pull request
    comes from a branch of its own, main grows by its merge, and only that branch is deleted."""

    def setUp(self):
        super().setUp()
        patient = self.tmp / "patient"
        patient.mkdir()
        for name, guard in PATIENT_GUARDS.items():
            real = shutil.which(name, path=self.env["PATH"])
            if real:  # no gh: the test skips
                (patient / name).write_text(PATIENT.format(real=shlex.quote(real), guard=guard,
                                                           rejected=PATIENT_REJECTED, faults=PATIENT_FAULTS))
                (patient / name).chmod(0o755)
        self.env["PATH"] = f"{patient}{os.pathsep}{self.env['PATH']}"

    def call(self, *command):
        """command in the test's environment: git in the owner's folder, gh outside any checkout."""
        return subprocess.run(command, cwd=self.tmp if command[0] == "gh" else self.repo,
                              env=self.env, capture_output=True, text=True)

    def must(self, *command):
        """command's output; when it fails, so does the test, in the server's own words."""
        done = self.call(*command)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def test_the_door_merges_a_real_pull_request_at_exactly_the_tested_commit(self):
        login = self.call("gh", "api", "user", "--jq", ".login") if shutil.which("gh") else None
        if login is None or login.returncode == 4:  # gh's own code for no login; offline fails below
            self.skipTest("gh is not logged in here, so GitHub cannot be reached")
        self.assertEqual(login.returncode, 0, login.stderr)
        self.stub.write_text(STUB)
        name = login.stdout.strip() + "/ceo-kernel-door-test"
        found = self.call("gh", "api", f"repos/{name}", "--silent")
        if "(HTTP 404)" in found.stderr:  # made only when missing, so once an account
            found = self.call("gh", "repo", "create", name, "--private")
            if found.returncode:  # refused, it may stand all the same, made by a run in parallel
                found.returncode = self.call("gh", "api", f"repos/{name}", "--silent").returncode
        self.assertEqual(found.returncode, 0, found.stderr)
        # git reaches GitHub with gh's credentials; the owner's own git config stays out.
        self.env.update(GIT_CONFIG_COUNT="2", GIT_CONFIG_KEY_0="credential.helper",
                        GIT_CONFIG_VALUE_0="", GIT_CONFIG_KEY_1="credential.helper",
                        GIT_CONFIG_VALUE_1=f"!{shutil.which('gh')} auth git-credential")
        self.git("remote", "add", "origin", f"https://github.com/{name}.git")
        main = ("git", "ls-remote", "--exit-code", "origin", "refs/heads/main")
        if self.call(*main).returncode == 2:
            for text in ("main starts", "main moves on"):  # once: main, deep enough to start behind
                (self.repo / "main.txt").write_text(text + "\n")
                self.git("add", "main.txt")
                self.git("commit", "-qm", text)
            pushed = self.call("git", "push", "-q", "origin", "main")
            if pushed.returncode:  # refused, it may stand all the same, pushed by a run in parallel
                pushed.returncode = self.call(*main).returncode
            self.assertEqual(pushed.returncode, 0, pushed.stderr)
        self.must("git", "fetch", "-q", "origin", "main")
        # The run starts a commit behind main, as after a merge not yet fetched, so that the door
        # joins main into it and pushes the join: main grows by the one merge.
        self.must("git", "update-ref", "refs/remotes/origin/main", "refs/remotes/origin/main~")
        slug = f"001-real-{time.strftime('%Y%m%d-%H%M%S')}-{os.urandom(3).hex()}"  # filed: a number, then a name
        self.addCleanup(self.call, "git", "push", "-q", "origin", "--delete", f"refs/heads/order/{slug}")
        self.commit_order(f"{slug}.md", order_text(f"test -f {slug}.txt"))
        run = self.ceo("run", f"orders/{slug}.md", "--worker", self.model("own"))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertTrue(self.read(slug)["pr"], self.read(slug)["reason"])
        review = self.ceo("review", f"orders/{slug}.md", "--reviewer", self.model("clean"))
        self.assertEqual(review.returncode, 0, review.stderr)
        self.assertEqual(self.read(slug, "review.json")["posted"], "comment")
        door = self.ceo("door")
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        result = self.read(slug)
        view = json.loads(self.must("gh", "pr", "view", str(result["pr"]), "-R", name, "--json",
                                    "state,headRefOid,mergeCommit,reviews"))
        self.assertEqual((view["state"], view["headRefOid"]), ("MERGED", result["merge_commit"]))
        self.assertEqual(result["merged"], view["mergeCommit"]["oid"])
        self.assertEqual(result["merged"], result["merge_commit"])
        self.assertIn("survives", view["reviews"][0]["body"])
        self.assertNotIn(f"order/{slug}", self.must("git", "ls-remote", "origin"))
        self.must("git", "fetch", "-q", "origin", "main")  # other runs may have merged since
        self.assertEqual(self.must("git", "rev-parse", result["merged"] + "^{tree}"),
                         self.must("git", "rev-parse", result["joins"][-1] + "^{tree}"))
        self.assertEqual(self.call("git", "merge-base", "--is-ancestor", result["merged"],
                                   "refs/remotes/origin/main").returncode, 0, "the merge is not on main")
        self.assertFalse((self.repo / ".ceo" / "wt" / slug).exists())


if __name__ == "__main__":
    unittest.main()
