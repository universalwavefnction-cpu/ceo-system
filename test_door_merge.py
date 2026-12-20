"""The pull request door end to end: a run becomes a merged pull request on a local bare origin and a fake gh."""
import json
import os
import shlex
import signal
import subprocess
import sys
import time

import ceo
from ceo import held
from test_ceo import order_text
from test_door import DoorCase
from test_tick import CEO


class Door(DoorCase):
    def test_a_run_starts_while_another_holds_the_repository_config(self):
        # Found by the real proof: two runs started at once raced for .git/config's lock, as
        # a branch made from origin/main wrote its upstream there.
        self.commit_order("039-config.md", order_text("test -f 039-config.txt"))
        lock = self.repo / ".git" / "config.lock"
        lock.touch()  # held, as by a second run starting at the same moment
        run = self.ceo("run", "orders/039-config.md", "--worker", self.model("own"))
        lock.unlink()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.read("039-config")["state"], "done")

    def test_two_filed_orders_become_two_merged_pull_requests_and_leave_nothing_behind(self):
        (self.repo / "VISION.md").write_text("A kernel that keeps a project moving.\n")
        self.gate()
        for name in ("040-a", "041-b"):
            (self.repo / "orders" / f"{name}.md").write_text(order_text(f"test -f {name}.txt"))
        self.commit_all("two orders filed")  # in orders/ at the same time
        began, checked = self.main(), self.tmp / "checked"
        # A live tick's --checker is accepted and ignored: no check of a merge against the vision starts.
        work = ("--worker", self.model("own"), "--reviewer", self.model("clean"),
                "--checker", shlex.join(["touch", str(checked)]))
        self.tick_while(lambda: all("cleared" in ceo.read_json(self.run_dir(name) / "result.json")
                                    for name in ("040-a", "041-b")), "both merged", *work)
        self.wait_for(lambda: not held(self.repo / ".ceo" / "locks" / "door.lock"), "the door ended")
        self.tick(*work)  # the pass that pulls after the last merge
        # They land one after the other or in one check, by how the tick's passes fall: each merge commit's first
        # parent the one before it, from began; the oldest review merges first, whichever pull request it is.
        results = [self.read(name) for name in ("040-a", "041-b")]
        prs = self.server()
        self.assertEqual([pr["state"] for pr in prs], ["MERGED", "MERGED"])
        self.assertEqual(sorted((result["pr"], result["merged"]) for result in results),
                         sorted((pr["number"], pr["mergeCommit"]["oid"]) for pr in prs))
        merges = sorted({result["merged"] for result in results}, key=lambda merged: self.on_origin(f"{merged}^") != began)
        self.assertEqual([self.on_origin(f"{merged}^") for merged in merges], [began, *merges[:-1]])
        self.assertEqual(self.main(), merges[-1])
        tested = self.marks.read_text().split()
        self.assertEqual(len(tested), len(merges), "gate.sh ran more than once a merge")
        heads = {result["merged"]: result["head"] for result in results}
        if len(merges) == 2:  # one at a time: the first joined nothing, main being as it began; the second, the first
            self.assertEqual(tested[0], heads[merges[0]])
            self.assertEqual([self.on_origin(f"{tested[1]}^1"), self.on_origin(f"{tested[1]}^2")],
                             [heads[merges[1]], merges[0]])
        else:  # in one check: the joined commit's parents the two reviewed heads
            self.assertEqual({self.on_origin(f"{tested[0]}^1"), self.on_origin(f"{tested[0]}^2")},
                             {result["head"] for result in results})
        for result in results:
            self.assertEqual(result["title"], "An order")
            self.assertFalse((self.repo / result["worktree"]).exists())
        self.assertEqual(self.git("branch", "--list", "order/*"), "")
        self.assertEqual(self.on_origin("refs/heads/order/040-a") + self.on_origin(
            "refs/heads/order/041-b"), "", "a branch on origin was kept")
        for pr in prs:  # the kernel's review on each, as a comment: GitHub refuses an approval
            self.assertEqual(len(pr["reviews"]), 1)
            self.assertTrue(pr["reviews"][0].startswith("The CEO kernel's review: survives."))
            self.assertIn("Order: `orders/04", pr["body"])
        for name in ("040-a", "041-b"):
            self.assertEqual(self.read(name, "review.json")["posted"], "comment")
            self.assertFalse((self.run_dir(name) / "vision.json").exists())
        self.assertFalse(checked.exists(), "a checker was started")
        # The clean folder on main was pulled, and only that changed in it.
        self.assertEqual(self.git("rev-parse", "main"), merges[-1])
        self.assertTrue((self.repo / "040-a.txt").is_file() and (self.repo / "041-b.txt").is_file())
        self.assertEqual(self.git("status", "--porcelain"), "?? STATUS.md")
        self.assertNotIn("behind origin", (self.repo / "STATUS.md").read_text())
        for call in self.calls():  # every gh names its repository and runs in no checkout
            self.assertIn("-R", call["args"])
            self.assertEqual(call["checkout"], "", call)

    def test_a_review_that_fails_or_is_blocked_never_merges(self):
        self.one_round()  # the door's refusal alone is under test: already revised at round_cap=1 so fix_moves files nothing
        self.commit_order("042-fails.md", order_text("test -f 042-fails.txt").replace(
            "\n## Goal", "\nRevises: orders/000-prior.md\n\n## Goal", 1))
        self.assertEqual(self.ceo("run", "orders/042-fails.md", "--worker", self.model("own")).returncode, 0)
        self.ceo("review", "orders/042-fails.md", "--reviewer", self.model("doubt"), "--timeout=1800")
        self.reviewed("043-blocked", reviewer="endless", timeout=1)
        main = self.main()
        door = self.door()
        self.assertEqual((door.returncode, door.stdout), (0, ""))
        self.assertNotIn("door", self.tick())
        self.assertEqual(self.main(), main)
        fails, blocked = self.server()
        self.assertEqual((fails["state"], blocked["state"]), ("OPEN", "OPEN"))
        # GitHub refuses one's own change requests; a comment carries them.
        self.assertEqual(len(fails["reviews"]), 1)
        self.assertIn("fails", fails["reviews"][0])
        self.assertIn("`test -f proof` exits 1", fails["reviews"][0])
        self.assertEqual(blocked["reviews"], [])
        for name in ("042-fails", "043-blocked"):
            self.assertNotIn("merged", self.read(name))
            self.assertTrue((self.repo / ".ceo" / "wt" / name).is_dir())

    def test_a_committed_answer_cannot_replace_a_fresh_review(self):
        # The fresh reviewer may write exactly the same bytes as an earlier committed answer.
        answer = json.dumps({"summary": "checked the work", "findings": []})
        path = self.repo / "REVIEW.json"
        for number, (seeded, reviewer, verdict, state) in enumerate((
                (False, "silent", "retry", "OPEN"), (True, "clean", "survives", "MERGED"),
                (True, "silent", "retry", "OPEN"))):
            with self.subTest(seeded=seeded, reviewer=reviewer):
                if seeded and not path.exists():
                    path.write_text(answer)
                    self.commit_all("retain an earlier review answer")
                name = f"{907 + number}-review-provenance"
                result = self.reviewed(name, reviewer=reviewer)
                review = self.read(name, "review.json")
                main = self.main()
                door = self.door()
                self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
                self.assertEqual((review["verdict"], review["reviewer_exit"], self.server()[-1]["state"]),
                                 (verdict, 0, state))
                if reviewer == "silent":
                    self.assertIn("without an answer", review["reason"])
                    self.assertEqual((self.main(), self.server()[-1]["reviews"]), (main, []))
                if seeded:
                    self.assertEqual(path.read_text(), answer)
                    self.assertEqual(self.git("show", f"{result['head']}:REVIEW.json"), answer)

    def test_a_conflict_needs_attention_with_its_files_and_its_pull_request_stays_open(self):
        (self.repo / "STATUS.md").write_text("# Status\n\n## Held\n\n## Finished\n")
        self.commit_all("status")
        for name in ("044-x", "045-y"):
            self.reviewed(name, worker="same", done_when="test -f shared.txt")
        self.assertEqual(self.door().returncode, 0)
        main = self.main()
        door = self.door()
        self.assertEqual(door.returncode, 1, door.stdout)
        result = self.read("045-y")
        self.assertEqual(result["conflicts"], ["shared.txt"])
        self.assertIn("conflicts with main in shared.txt", result["attention"])
        self.assertNotIn("merged", result)
        self.assertEqual((self.main(), self.server()[1]["state"]), (main, "OPEN"))
        self.assertTrue((self.repo / ".ceo" / "wt" / "045-y").is_dir())
        self.assertEqual(self.door().stdout, "", "a run that needs attention was taken again")
        # Only status is under test; the login gate keeps any detached model from outliving the scratch repo.
        (conf := self.repo / "ceo.toml").write_text("stall_minutes = 0\n" + conf.read_text())  # the alarm's clock
        self.idle_tick()  # it files 045-y's join round, as for any filed order, and the outage keeps it unstarted:
        self.idle_tick()  # past its stall clock, a line of its own above, then its stop's
        join = f"045-join-{result['head'][:7]}"
        self.assertEqual(self.moved(main), [f"orders/{join}.md"])
        status = (self.repo / "STATUS.md").read_text().splitlines()
        at = status.index("## Held")
        self.assertRegex(status[at + 1], rf"^- `{join}` is eligible and not started: the login of ")
        self.assertTrue(status[at + 2].startswith(f"- `{join}` held since "), status)
        self.assertEqual(status[at + 3], f"- `orders/045-y.md` is held: {result['attention']}")
        self.assertEqual(sum("045-y" in line for line in status), 1)

    def test_a_joined_commit_that_fails_its_tests_twice_fails_its_review_and_nothing_merges(self):
        self.gate("test ! -f 046-a.txt || test ! -f 047-b.txt")  # each alone passes; both, never
        self.reviewed("046-a")
        self.assertEqual(self.door().returncode, 0)
        self.reviewed("047-b")  # reviewed once 046-a merged: the joined commit that fails is 047-b on a main holding it
        main = self.main()
        self.assertEqual(self.door().returncode, 2)
        self.assertNotIn("attention", self.read("047-b"))
        self.assertEqual(self.door().returncode, 1)
        self.assertNotIn("attention", self.read("047-b"))
        self.assertRegex(self.read("047-b", "review.json")["door"],
                         r"^\./gate\.sh exited 1 on the joined commit [0-9a-f]{40}: gate-test: \(no output\); on its retry, "
                         r"\./gate\.sh exited 1 on the joined commit [0-9a-f]{40}: gate-test: \(no output\)\.\n\n    ")
        self.assertEqual((self.main(), self.server()[1]["state"]), (main, "OPEN"))
        self.assertTrue((self.repo / ".ceo" / "wt" / "047-b").is_dir())

    def test_the_server_refuses_a_head_other_than_the_tested_commit_and_nothing_unreviewed_lands(self):
        result = self.reviewed("048-push")
        main, git_dir = self.main(), f"--git-dir={self.origin}"
        ref = "refs/heads/order/048-push"
        # Someone pushes to the branch after the door's tests, just before the server merges.
        late = (f'h=$(git {git_dir} rev-parse {ref}) && c=$(git {git_dir} commit-tree "$h^{{tree}}" '
                f'-p "$h" -m unreviewed) && git {git_dir} update-ref {ref} "$c"')
        env = {**self.env, "FAKE_GH_BEFORE_MERGE": late}
        door = self.door(env=env)
        self.assertEqual(door.returncode, 2, door.stdout)
        self.assertEqual((self.main(), self.server()[0]["state"]), (main, "OPEN"))
        self.assertEqual(self.door().returncode, 1)
        self.assertEqual(self.read("048-push")["attention"], "its branch on origin moved after its review")
        self.assertEqual((self.main(), self.server()[0]["state"]), (main, "OPEN"))
        self.assertTrue((self.repo / result["worktree"]).is_dir())

    def test_moving_main_refuses_the_whole_push_then_tests_the_new_combination(self):
        for moment in ("before", "during"):
            with self.subTest(moment=moment):
                c = DoorCase()
                c.setUp()
                try:
                    (c.repo / "palette").write_text("blue\n")
                    c.commit_all("initial API")
                    c.gate("test ! -e widget || cmp -s palette widget")
                    slug = "903-moving-main"
                    c.commit_order(slug + ".md", order_text("test -f widget"))
                    worker = shlex.join(["sh", "-c", "cat >/dev/null; cp palette widget; "
                                         "git add widget; git commit -qm widget"])
                    self.assertEqual(c.ceo("run", "orders/" + slug + ".md", "--worker", worker).returncode, 0)
                    self.assertEqual(c.ceo("review", "orders/" + slug + ".md",
                                           "--reviewer", c.model("clean")).returncode, 0)
                    head = c.on_origin("refs/heads/order/" + slug)
                    advance = c.tmp / "advance.sh"
                    advance.write_text("set -e\ncd " + shlex.quote(str(c.repo)) + "\n"
                                       "printf 'red\\n' > palette\ngit add palette\n"
                                       "git commit -qm concurrent-change\n./gate.sh\n"
                                       "git push -q origin main\n")
                    env = dict(c.env)
                    if moment == "before":
                        env["FAKE_GH_BEFORE_MERGE"] = shlex.join(["sh", str(advance)])
                    else:
                        # Advance main after receive-pack advertised its old tip: the real server
                        # must reject the transaction, not just a client-side stale lease check.
                        hook = c.origin / "hooks" / "pre-receive"
                        hook.write_text(f"#!{sys.executable}\nimport os, subprocess, sys\n"
                                        "updates = sys.stdin.read()\n"
                                        "if 'refs/heads/order/' not in updates or 'refs/heads/main' not in updates:\n"
                                        "    sys.exit(0)\n"
                                        "env = dict(os.environ)\n"
                                        "for key in ('GIT_DIR', 'GIT_OBJECT_DIRECTORY', "
                                        "'GIT_ALTERNATE_OBJECT_DIRECTORIES', 'GIT_QUARANTINE_PATH'):\n"
                                        "    env.pop(key, None)\n"
                                        f"subprocess.run(['sh', {str(advance)!r}], env=env, check=True)\n")
                        hook.chmod(0o755)
                    door = c.door(env=env)
                    self.assertEqual(door.returncode, 2, door.stdout + door.stderr)
                    self.assertEqual(c.server()[0]["state"], "OPEN")
                    self.assertEqual(c.on_origin("refs/heads/order/" + slug), head)
                    self.assertEqual(c.main(), c.git("rev-parse", "main"))
                    self.assertEqual(c.git("show", "main:palette"), "red")
                    self.assertFalse((c.repo / "widget").exists())
                    self.assertEqual(c.ceo("door").returncode, 2)
                    self.assertEqual(c.ceo("door").returncode, 1)
                    self.assertNotIn("attention", c.read(slug))
                    review = c.read(slug, "review.json")
                    self.assertEqual(review["verdict"], "fails")
                    self.assertIn("./gate.sh exited 1", review["door"])
                finally:
                    c.doCleanups()

    def test_a_merge_the_server_judges_or_shows_late_is_tried_again_and_lands(self):
        # A refused push is retried on the next pass; GitHub can also show a merge late.
        self.reviewed("054-slow")
        env = {**self.env, "FAKE_GH_SLOW": str(self.tmp / "judged"),
               "FAKE_GH_LATE": str(self.tmp / "shown")}
        self.assertEqual(self.door(env=env).returncode, 2)
        self.assertEqual(self.server()[0]["state"], "OPEN")
        door = self.door(env=env)
        self.assertEqual(door.returncode, 0, door.stdout)
        self.assertEqual(self.server()[0]["state"], "MERGED")
        self.assertTrue(self.settled("054-slow"))
        self.assertTrue((self.tmp / "shown").exists())
        self.assertFalse(any(call["args"][:2] == ["pr", "merge"] for call in self.calls()))

    def test_a_commit_pushed_on_the_reviewed_commit_is_never_replaced_and_needs_attention(self):
        result = self.reviewed("055-fix")
        side, ref = self.tmp / "side", "refs/heads/order/055-fix"
        # The owner fixes the pull request after its review, from a clone of their own.
        subprocess.run(["git", "clone", "-q", "-b", "order/055-fix", str(self.origin), str(side)],
                       env=self.env, check=True)
        (side / "fix.txt").write_text("the owner's fix\n")
        for step in (("config", "maintenance.auto", "false"),
                     ("add", "fix.txt"), ("commit", "-qm", "the owner's fix"),
                     ("push", "-q", "origin", f"HEAD:{ref}")):
            subprocess.run(["git", "-C", str(side), *step], env=self.env, check=True,
                           capture_output=True)
        fixed, main = self.on_origin(ref), self.main()
        door = self.door()
        self.assertEqual(door.returncode, 1, door.stdout)
        self.assertEqual(self.read("055-fix")["attention"], "its branch on origin moved after its review")
        self.assertEqual((self.server()[0]["state"], self.on_origin(ref), self.main()),
                         ("OPEN", fixed, main), "the owner's commit was pushed away")
        self.assertTrue((self.repo / result["worktree"]).is_dir())

    def test_a_door_killed_before_or_after_the_merge_is_settled_by_the_next_pass(self):
        self.reviewed("049-first")
        self.git("commit", "-q", "--allow-empty", "-m", "main moves")  # so the door pushes a join
        self.git("push", "-q", "origin", "main")
        for moment, name in (("before", "049-first"), ("after", "049-first")):
            with self.subTest(moment):
                env = {**self.env, "FAKE_GH_KILL": f"{moment}:{self.tmp / moment}"}
                killed = self.door(env=env)
                self.assertEqual(killed.returncode, -signal.SIGKILL, killed.stdout)
                self.assertEqual(self.server()[0]["state"], "OPEN" if moment == "before" else "MERGED")
                self.assertNotIn("merged", self.read(name))
        # Merged on the server, unrecorded here: the next pass reads the server and clears it away.
        self.assertIn("started the door", self.tick())
        self.wait_for(lambda: self.settled("049-first"), "the merged run was settled")
        self.assertEqual(self.read("049-first")["merged"], self.server()[0]["mergeCommit"]["oid"])
        self.assertFalse((self.repo / ".ceo" / "wt" / "049-first").exists())
        self.assertEqual(self.on_origin("refs/heads/order/049-first"), "")

    def test_a_join_pushed_by_a_killed_door_is_tested_and_merged_by_the_next(self):
        self.reviewed("050-again")
        self.git("commit", "-q", "--allow-empty", "-m", "main moves")
        self.git("push", "-q", "origin", "main")
        env = {**self.env, "FAKE_GH_KILL": f"before:{self.tmp / 'once'}"}
        self.assertEqual(self.door(env=env).returncode, -signal.SIGKILL)
        pushed = self.on_origin("refs/heads/order/050-again")
        self.assertEqual(self.on_origin(f"{pushed}^1"), self.read("050-again")["head"])
        self.git("commit", "-q", "--allow-empty", "-m", "main moves again")
        self.git("push", "-q", "origin", "main")
        door = self.door()
        self.assertEqual(door.returncode, 0, door.stdout)
        self.assertEqual(self.server()[0]["state"], "MERGED")
        self.assertTrue(self.settled("050-again"))

    def test_a_published_merge_is_not_repeated_while_github_shows_its_merge_late(self):
        self.reviewed("056-late")
        self.assertEqual(self.door(env={**self.env, "FAKE_GH_KILL": f"after:{self.tmp / 'killed'}"})
                         .returncode, -signal.SIGKILL)
        merged = self.main()
        self.assertEqual(self.door(env={**self.env, "FAKE_GH_LATE": str(self.tmp / "late")})
                         .returncode, 0)
        self.assertEqual(self.main(), merged)
        self.assertNotIn("attention", self.read("056-late"))
        self.assertEqual(self.door().returncode, 0)
        self.assertEqual(self.read("056-late")["merged"], merged)
        self.assertTrue(self.settled("056-late"))

    def test_the_door_with_the_owners_folder_dirty_changes_nothing_in_it(self):
        (self.repo / "notes.txt").write_text("the owner's notes\n")
        self.commit_all("notes")
        self.reviewed("051-dirty")
        (self.repo / "notes.txt").write_text("the owner's notes, changed and not committed\n")
        (self.repo / "staged.txt").write_text("staged by the owner\n")
        self.git("add", "staged.txt")
        (self.repo / "loose.txt").write_text("untracked\n")
        before = self.folder()
        door = self.door()
        self.assertEqual(door.returncode, 0, door.stdout)
        self.assertEqual(self.server()[0]["state"], "MERGED")
        self.assertEqual(self.folder(), before, "the door changed the owner's folder")
        # The tick pulls nothing into a dirty folder and says how far main is behind.
        # Hold off new model work through the login gate so cleanup cannot race a detached model.
        self.idle_tick()
        *after, status, files = self.folder()
        self.assertEqual(after, list(before[:4]))
        self.assertEqual(status.replace("?? STATUS.md\n", ""), before[4])
        self.assertEqual({p: t for p, t in files.items() if p not in ("STATUS.md", "RETURN.md")}, before[5])
        self.assertIn("main is 2 behind origin\n", (self.repo / "STATUS.md").read_text())

    def test_a_clean_folder_is_pulled_only_on_main_and_the_line_goes_once_it_caught_up(self):
        self.reviewed("052-pull")
        self.git("checkout", "-q", "-b", "elsewhere")
        here = self.git("rev-parse", "HEAD")
        self.assertEqual(self.door().returncode, 0)
        self.idle_tick()  # exercise the pull without starting a detached model
        self.assertIn("main is 2 behind origin", (self.repo / "STATUS.md").read_text())
        self.assertEqual([self.git("rev-parse", "main"), self.git("rev-parse", "elsewhere")],
                         [here, here], "a branch of the owner's moved")
        self.assertFalse((self.repo / "052-pull.txt").exists())
        self.git("checkout", "-q", "main")
        self.idle_tick()
        self.assertEqual(self.git("rev-parse", "main"), self.main())
        self.assertTrue((self.repo / "052-pull.txt").is_file())
        self.assertNotIn("behind origin", (self.repo / "STATUS.md").read_text())

    def test_an_untracked_folder_is_kept_when_main_is_pulled_and_the_behind_line_goes(self):
        self.reviewed("059-untracked")
        kept = self.repo / "kept" / "notes.txt"
        kept.parent.mkdir()
        kept.write_text("the owner's untracked notes\n")
        self.git("checkout", "-q", "-b", "elsewhere")
        self.assertEqual(self.door().returncode, 0)
        self.idle_tick()
        self.assertIn("main is 2 behind origin", (self.repo / "STATUS.md").read_text())
        self.git("checkout", "-q", "main")
        self.idle_tick()
        self.assertEqual(self.git("rev-parse", "main"), self.main())
        self.assertEqual(self.git("rev-parse", "HEAD"), self.main())
        self.assertEqual((self.repo / "059-untracked.txt").read_text(), "059-untracked.txt\n")
        self.assertEqual(kept.read_text(), "the owner's untracked notes\n")
        self.assertIn("?? kept/notes.txt", self.git("status", "--porcelain", "-uall").splitlines())
        self.assertNotIn("behind origin", (self.repo / "STATUS.md").read_text())

    def test_an_untracked_file_the_pull_would_overwrite_leaves_the_folder_and_main_behind(self):
        self.reviewed("060-untracked")
        clash = self.repo / "060-untracked.txt"
        clash.write_text("the owner's own file\n")
        before = self.folder()
        self.assertEqual(self.door().returncode, 0)
        self.assertEqual(self.server()[0]["state"], "MERGED")
        self.assertEqual(self.folder(), before)
        self.idle_tick()
        *after, status, files = self.folder()
        self.assertEqual(after, list(before[:4]), "the refused pull moved HEAD, main or the index")
        self.assertEqual([line for line in status.splitlines() if line != "?? STATUS.md"],
                         before[4].splitlines())
        self.assertEqual({p: t for p, t in files.items() if p not in ("STATUS.md", "RETURN.md")}, before[5])
        self.assertEqual(clash.read_text(), "the owner's own file\n")
        self.assertIn("main is 2 behind origin\n", (self.repo / "STATUS.md").read_text())

    def test_a_main_with_commits_of_the_owners_own_is_never_merged_into(self):
        self.reviewed("056-ahead")
        (self.repo / "mine.txt").write_text("the owner's own work, not pushed\n")
        self.git("add", "mine.txt")
        self.git("commit", "-qm", "the owner's own commit")
        own = self.git("rev-parse", "HEAD")
        self.assertEqual(self.door().returncode, 0)
        self.idle_tick()  # exercise the pull without starting a detached model
        self.assertEqual(self.git("rev-parse", "main"), own, "the tick merged into the owner's main")
        self.assertIn("main is 2 behind origin", (self.repo / "STATUS.md").read_text())

    def test_a_tick_stopped_while_it_pulls_leaves_the_folder_pulled_whole(self):
        self.git("config", "gc.auto", "0")  # no git of the test's own at work in the background
        for sig, name, code in ((signal.SIGINT, "057-int", 130),
                                (signal.SIGTERM, "058-term", -signal.SIGTERM)):
            with self.subTest(sig.name):
                self.reviewed(name, worker="many", done_when=f"test -f {name}/19999.md")
                self.assertEqual(self.door().returncode, 0)
                # This pull-only test holds off model work through the real login gate.
                (self.repo / ".ceo" / "login.json").write_text(json.dumps(
                    {"*": [time.time(), "test login unavailable"]}))
                tick = subprocess.Popen([sys.executable, str(CEO), "tick"],
                                        cwd=self.repo, env=self.env, start_new_session=True,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                while not (self.repo / name).exists() and tick.poll() is None:
                    time.sleep(0.002)
                # git holds the index while it writes the merged files into the folder.
                pulling = (self.repo / ".git" / "index.lock").exists() and tick.poll() is None
                self.assertTrue(pulling, "the tick was not caught while it pulled")
                os.killpg(tick.pid, sig)  # Ctrl-C reaches the tick's whole group; a stop, SIGTERM
                self.assertEqual(tick.wait(timeout=120), code)
                self.assertFalse((self.repo / ".git" / "index.lock").exists(), "git outlived it")
                self.assertEqual(self.git("rev-parse", "main"), self.main())
                self.assertEqual(self.git("status", "--porcelain", "--", ":!STATUS.md"), "")
                self.assertEqual(len(list((self.repo / name).iterdir())), 20000)
                self.tick()
                self.assertNotIn("behind origin", (self.repo / "STATUS.md").read_text())

    def test_a_second_door_is_refused_while_one_is_at_work(self):
        self.gate(f'touch "{self.tmp}/paused"; while [ ! -e "{self.release}" ]; do sleep 0.05; done')
        self.reviewed("053-slow")
        door = self.ceo_bg("door")
        self.wait_for((self.tmp / "paused").exists, "the door runs gate.sh")
        second = self.door()
        self.assertEqual(second.returncode, 2)
        self.assertRegex(second.stderr, r"^ceo: refused: [^\n]+\.\n$")
        self.assertNotIn("started the door", self.tick())
        self.release.touch()
        door.communicate(timeout=60)
        self.assertEqual(door.returncode, 0)
