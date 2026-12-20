"""Conflict joins with real ticks, doors and git; only the models and GitHub are stubs."""
import importlib
import json
import os
import shlex
import sys
import unittest
import unittest.mock

import ceo
from test_ceo import order_text
from test_door import DoorCase


JOINER = r'''
import os, re, subprocess, sys
asked = re.search(r"git merge --no-edit ([0-9a-f]{40})", sys.stdin.read())
if asked:  # a join merges its original head and keeps both sides of every conflicting line
    if subprocess.run(["git", "merge", "-q", "--no-edit", asked[1]]).returncode:
        for name in subprocess.run(["git", "diff", "--name-only", "--diff-filter=U"], capture_output=True,
                                   text=True, check=True).stdout.split():
            with open(name) as source:
                kept = [line for line in source if not line.startswith(("<<<<<<<", "=======", ">>>>>>>"))]
            with open(name, "w") as target:
                target.writelines(kept)
            subprocess.run(["git", "add", name], check=True)
        subprocess.run(["git", "commit", "-q", "--no-edit"], check=True)
else:
    with open("shared.txt", "w") as target:
        target.write(os.path.basename(os.getcwd()) + "\n")
    subprocess.run(["git", "add", "shared.txt"], check=True)
    subprocess.run(["git", "commit", "-qm", "same"], check=True)
'''


def __getattr__(name):  # Join moved to test_join_merge.py; dir() omits it so unittest loads each test once
    if name == "Join":
        return getattr(importlib.import_module("test_join_merge"), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


class JoinRounds(DoorCase):
    def setUp(self):
        super().setUp()
        self.started_agents = []
        self.addCleanup(self.wait_agents)

    def tick(self, *args):
        out = super().tick(*args)
        for kind, order in ceo.re.findall(r"ceo: started the (run|review) of (orders/[^\s]+\.md)", out):
            self.started_agents.append((kind, ceo.slugify(ceo.Path(order).stem)))
        return out

    def wait_done(self, slug):
        self.wait_for(lambda: ceo.read_json(self.run_dir(slug) / "result.json").get("state") == "done"
                      and not ceo.held(self.repo / ".ceo/locks" / f"{slug}.run"), f"{slug} done")

    def wait_agents(self):
        ceo_dir = self.repo / ".ceo"
        for kind, slug in self.started_agents:
            rec, lock = self.run_dir(slug) / ceo.RECORD[kind], ceo_dir / "locks" / f"{slug}.{kind}"
            self.wait_for(lambda r=rec, l=lock: r.exists() and not ceo.held(l), f"{kind} {slug}")
        self.wait_for(lambda: not any(ceo.held(p) for p in [
            *(ceo_dir / "locks").glob("*"), *(ceo_dir / "plan-starts").glob("*"),
            *(ceo_dir / "decisions").glob("*/launch"), *(ceo_dir / "decisions").glob("*/lock")])
            and not any(ceo.groups_alive(ceo.read_json(p)) for p in (ceo_dir / "locks").glob("*.json")), "agents")

    def file_join(self, order):
        row = ceo.order_snapshot(self.repo)[order]
        found = dict(order=order, head=self.git("rev-parse", "HEAD"), conflicts=["shared.txt"])
        files, _, joined = ceo.joining(self.repo, found, row)("HEAD")
        self.assertEqual(list(files), [joined])
        (self.repo / joined).write_text(files[joined])
        self.commit_all("File the conflict join")
        return joined, files[joined]

    def test_a_capped_join_asks_its_ceo_once_and_can_be_cut(self):
        order = "orders/901-round-3.md"
        self.commit_order("901-round-3.md", "ROUND: 3\n" + order_text("test -f built"))
        for _ in range(4):
            order, text = self.file_join(order)
            self.assertIn("\nROUND: 3\n", text.split("\n## ", 1)[0])
        joined, slug, reason = order, order[7:-3], "join 4 exceeds `join_cap` 3"
        waiting = self.repo / ".ceo/waiting" / f"{slug}.json"
        self.tick("--worker", self.model("build"))
        asked = ceo.read_json(waiting)
        self.assertEqual(asked.get("order"), joined, "the capped join never reached the CEO")
        self.assertEqual(asked.get("decision"), f"join-cap-{slug}")
        self.assertIn(reason, asked["question"])
        self.assertNotIn("round_cap", asked["question"])
        self.assertEqual(ceo.waiting_rows(self.repo), [])
        self.assertEqual(ceo.waiting_rows(self.repo, True), [waiting])
        status = (self.repo / "STATUS.md").read_text()
        self.assertIn(f"`{joined}`", status.split(ceo.THEIRS, 1)[1])
        self.assertIn(reason, status.split("## Held\n", 1)[1])
        self.tick("--worker", self.model("build"))
        self.assertEqual(ceo.read_json(waiting), asked)
        notices = [one for one in ceo.events(self.repo)[0]
                   if one.get("slug") == slug and one.get("event") == "waiting"]
        self.assertEqual(len(notices), 1)
        self.assertFalse(self.run_dir(slug).exists())
        self.assertEqual(self.git("branch", "--list", "order/*"), "")
        answer = self.ceo("answer", slug, "cut")
        self.assertEqual(answer.returncode, 0, answer.stderr)
        self.tick("--worker", self.model("build"))
        self.assertTrue((self.repo / joined).with_suffix(".cut").exists())
        self.assertFalse(waiting.exists())
        self.assertNotIn(reason, (self.repo / "STATUS.md").read_text())

    def test_a_stale_round_cap_waiting_row_on_a_fourth_join_is_replaced_with_join_cap(self):
        slug = "901-work"
        self.commit_order(f"{slug}.md", order_text("test -f built"))
        for number in range(1, 5):
            parent, slug = slug, f"901-join-{number:07x}"
            self.commit_order(f"{slug}.md", f"ROUND: {number}\nREPLACES: orders/{parent}.md\n" + order_text("test -f built"))
        path, waiting = f"orders/{slug}.md", self.repo / ".ceo/waiting" / f"{slug}.json"
        waiting.parent.mkdir(parents=True, exist_ok=True)
        old = "`ROUND: 4` exceeds `round_cap` 3"
        ceo.write_json(waiting, dict(order=path, title="An order", decision=f"round-cap-{slug}", detail=old,
                                     question=f"How should this stop proceed: {old}?", choices=ceo.DECIDE_CHOICES,
                                     time=ceo.now()))
        self.tick("--worker", self.model("build"))
        asked = ceo.read_json(waiting)
        self.assertEqual(asked.get("decision"), f"join-cap-{slug}")
        self.assertIn("join 4 exceeds `join_cap` 3", asked.get("question", ""))
        self.assertNotIn("round_cap", asked.get("question", ""))
        self.tick("--worker", self.model("build"))
        self.assertEqual(ceo.read_json(waiting), asked)

    def test_joins_keep_their_round_and_run_through_the_third_then_refuse_the_fourth(self):
        order = "orders/901-work.md"
        (self.repo / order).write_text(order_text("test -f built", goal="Example:\n```text\nROUND: 99\n```"))
        self.commit_all("File an unnumbered order")
        for count in (1, 2, 3, 4):
            with self.subTest(unnumbered_join=count):
                parent = order
                order, text = self.file_join(order)
                self.assertIn(f"\nROUND: 1\nREPLACES: {parent}\n", text.split("\n## ", 1)[0])
                snapshot = ceo.plan_snapshot(self.repo)
                decision = ceo.decide_plans(snapshot)
                self.assertEqual(decision["alone"] + decision["start"], [order] if count <= 3 else [])
                self.assertEqual(snapshot["orders"][order]["capped"], "" if count <= 3 else "join 4 exceeds `join_cap` 3")
        with (self.repo / "ceo.toml").open("a") as config:
            config.write("join_cap = 4\n")  # join_cap is fixed at 3, never raised by ceo.toml
        run = self.ceo("run", order, "--worker", self.model("build"))
        self.assertEqual(run.returncode, 2, run.stdout + run.stderr)
        self.assertIn("join 4 exceeds `join_cap` 3", run.stderr)
        self.assertFalse(self.run_dir(order[7:-3]).exists())
        self.assertEqual(self.git("branch", "--list", "order/*"), "")
        (self.repo / "plans").mkdir()
        self.commit_order("902-free.md", order_text("test -f built"))
        (self.repo / "plans/cap.md").write_text(f"# Cap\nat once 1\n- {order} — fourth join\n- orders/902-free.md — next\n")
        self.commit_all("Plan with fourth join")
        decision = ceo.decide_plans(ceo.plan_snapshot(self.repo))
        self.assertEqual(decision["states"]["plans/cap.md", order], "over join_cap")
        self.assertEqual(decision["start"], ["orders/902-free.md"])

    def test_second_and_third_joins_after_round_three_run_and_fourth_is_refused(self):
        joiner = self.tmp / "joiner.py"
        joiner.write_text(JOINER)
        join_cmd = shlex.join([sys.executable, "-B", str(joiner)])
        worker = shlex.join(["sh", "-c", "cat >/dev/null; printf 'worker\\n' > shared.txt; "
                             "git add shared.txt && git commit -qm work"])
        shared = self.repo / "shared.txt"
        shared.write_text("base\n")
        order = "orders/903-round-3.md"
        self.commit_order("903-round-3.md", "ROUND: 3\n" + order_text("grep -qx worker shared.txt"))
        self.assertEqual(self.ceo("run", order, "--worker", worker).returncode, 0)
        self.assertEqual(self.ceo("review", order, "--reviewer", self.model("clean")).returncode, 0)
        for conflict in (1, 2, 3, 4):
            shared.write_text(f"main-{conflict}\n")
            self.commit_all(f"Conflict {conflict}")
            self.assertEqual(self.door().returncode, 1)
            with unittest.mock.patch.dict(os.environ, self.env):
                ceo.join_moves(self.repo)
            self.git("pull", "-q", "--ff-only", "origin", "main")
            snapshot = ceo.plan_snapshot(self.repo)
            joined, row = next((p, r) for p, r in snapshot["orders"].items() if r["replaces"] == order)
            self.assertEqual(row["round"], 3)
            if conflict == 4:
                self.assertEqual(row["capped"], "join 4 exceeds `join_cap` 3")
                refused = self.ceo("run", joined, "--worker", join_cmd)
                self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
                self.assertIn("join 4 exceeds `join_cap` 3", refused.stderr)
                self.assertFalse(self.run_dir(joined[7:-3]).exists())
                break
            self.assertEqual(row["capped"], "")
            self.assertEqual(self.ceo("run", joined, "--worker", join_cmd).returncode, 0)
            self.assertEqual(self.ceo("review", joined, "--reviewer", self.model("clean")).returncode, 0)
            kept = self.git("show", f"{self.read(joined[7:-3])['head']}:shared.txt").splitlines()
            self.assertIn("worker", kept)
            self.assertIn(f"main-{conflict}", kept)
            order = joined

    def test_a_third_failed_round_still_ends_rounds_while_a_join_spends_none(self):
        for number, start_round, want_fix in ((904, 1, True), (905, 3, False)):
            slug = f"{number}-round-{start_round}"
            self.commit_order(f"{slug}.md", f"ROUND: {start_round}\n" + order_text("test -f built"))
            joined, _ = self.file_join(f"orders/{slug}.md")
            join_slug = joined[7:-3]
            self.assertEqual(self.ceo("run", joined, "--worker", self.model("build")).returncode, 0)
            self.assertEqual(self.ceo("review", joined, "--reviewer", self.model("doubt")).returncode, 1)
            with unittest.mock.patch.dict(os.environ, self.env):
                ceo.fix_moves(self.repo)
            self.git("pull", "-q", "--ff-only", "origin", "main")
            next_round = self.repo / "orders" / f"{number}-round-{start_round + 1}.md"
            self.assertEqual(next_round.exists(), want_fix, f"order {number} round {start_round}")
            if not want_fix:
                files = {p: (self.repo / p).read_text() for p in (f"orders/{slug}.md", joined)}
                entry, writes = ceo.ceo_decisions.transform(
                    json.dumps(dict(decision="round", reason="Try again.", order=order_text("test -f built"))),
                    files, dict(slug=join_slug, last_progress=0), 3, ceo.now())
                self.assertEqual(entry["decision"], "ask")
                self.assertIn("`ROUND: 4` exceeds `round_cap` 3", entry["reason"])
                self.assertNotIn(f"orders/{number}-round-4.md", writes)
                self.commit_order(f"{number}-round-4.md", f"ROUND: 4\nREPLACES: {joined}\n" + order_text("test -f built"))
                refused = self.ceo("run", f"orders/{number}-round-4.md", "--worker", self.model("build"))
                self.assertEqual(refused.returncode, 2)
                self.assertIn("`ROUND: 4` exceeds `round_cap` 3", refused.stderr)

    def test_tabbed_round_and_first_order_named_join(self):
        slug = "906-round-3"
        order = f"orders/{slug}.md"
        self.commit_order(f"{slug}.md", "ROUND:\t3\n" + order_text(f"grep -qx {slug} shared.txt"))
        self.assertEqual(ceo.order_snapshot(self.repo)[order]["round"], 3)
        self.assertEqual(self.ceo("run", order, "--worker", self.model("same")).returncode, 0)
        self.assertEqual(self.ceo("review", order, "--reviewer", self.model("clean")).returncode, 0)
        (self.repo / "shared.txt").write_text("main\n")
        self.commit_all("Conflict")
        self.assertEqual(self.door().returncode, 1)
        head = self.read(slug)["head"]
        with unittest.mock.patch.dict(os.environ, self.env, clear=True):
            ceo.join_moves(self.repo)
        join_text = self.git("show", f"origin/main:orders/906-join-{head[:7]}.md")
        self.assertIn("ROUND: 3", join_text.split("\n## ", 1)[0].splitlines())
        first = "orders/907-join-abcdef0.md"
        self.commit_order("907-join-abcdef0.md", order_text("test -f built", title="Join abcdef0"))
        current = first
        for _ in range(3):
            current, _ = self.file_join(current)
        ran = self.ceo("run", current, "--worker", self.model("build"))
        self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
        fourth, _ = self.file_join(current)
        refused = self.ceo("run", fourth, "--worker", self.model("build"))
        self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
        self.assertIn("join 4 exceeds `join_cap` 3", refused.stderr)

    def commit_joins(self, number, count=4, first_head="", round_=1):
        base, parent = order_text("test -f built"), f"orders/{number}-work.md"
        self.commit_order(f"{number}-work.md", first_head + base)
        for join in range(1, count + 1):
            slug = f"{number}-join-{join:07x}"
            self.commit_order(f"{slug}.md", f"ROUND: {round_}\nREPLACES: {parent}\n" + base)
            parent = f"orders/{slug}.md"
        return slug, parent

    def use_ceo(self, code):
        decider = self.tmp / "decider.py"
        decider.write_text(code)
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write(f"stall_minutes = 0\nceo = {json.dumps(shlex.join([sys.executable, str(decider)]))}\n")

    def wait_decision(self, order, kind=None):
        self.wait_for(lambda: any(ceo.read_json(p).get("order") == order
                                  and (kind is None or ceo.read_json(p).get("decision") == kind)
                                  for p in (self.repo / ".ceo/decisions").glob("*/applied.json")), f"{order} {kind}")

    def test_old_rule_pending_joins_through_the_third_run_regardless_of_round_header(self):
        base, join1 = order_text("test -f built"), "908-join-0000001"
        self.commit_order("908-round-3.md", "ROUND: 3\n" + base)
        self.commit_order(f"{join1}.md", "ROUND: 4\nREPLACES: orders/908-round-3.md\n" + base)
        (self.repo / "plans").mkdir()
        (self.repo / "plans/pending.md").write_text("# Pending\n- orders/908-round-3.md — old-rule join\n")
        self.commit_all("Plan with pending old-rule join")
        waiting, old = self.repo / ".ceo/waiting" / f"{join1}.json", "`ROUND: 4` exceeds `round_cap` 3"
        waiting.parent.mkdir(parents=True, exist_ok=True)
        ceo.write_json(waiting, dict(order=f"orders/{join1}.md", title="An order", decision=f"round-cap-{join1}",
                                     detail=old, question=f"How should this stop proceed: {old}?",
                                     choices=ceo.DECIDE_CHOICES, time=ceo.now()))
        self.assertEqual(ceo.plan_snapshot(self.repo)["orders"][f"orders/{join1}.md"]["capped"], "")
        self.tick("--worker", self.model("build"))
        self.assertFalse(waiting.exists(), "stale round-cap row blocked a pending old-rule join")
        self.wait_done(join1)
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write("round_cap = 1\n")  # joins 2 and 3 still run regardless of failed-round count
        parent = f"orders/{join1}.md"
        for number, round_ in ((2, 5), (3, 6)):
            slug = f"908-join-{number:07x}"
            self.commit_order(f"{slug}.md", f"ROUND: {round_}\nREPLACES: {parent}\n" + base)
            parent = f"orders/{slug}.md"
            snap = ceo.plan_snapshot(self.repo)
            self.assertEqual((snap["orders"][parent]["capped"], ceo.decide_plans(snap)["capped"]), ("", []))
        ran = self.ceo("run", parent, "--worker", self.model("build"))
        self.assertEqual((ran.returncode, self.read(parent[7:-3])["state"]), (0, "done"), ran.stdout + ran.stderr)
        join4 = "orders/908-join-0000004.md"
        self.commit_order("908-join-0000004.md", f"ROUND: 7\nREPLACES: {parent}\n" + base)
        self.assertEqual(ceo.plan_snapshot(self.repo)["orders"][join4]["capped"], "join 4 exceeds `join_cap` 3")
        refused = self.ceo("run", join4, "--worker", self.model("build"))
        self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
        self.assertIn("join 4 exceeds `join_cap` 3", refused.stderr)

    def test_fourth_join_enters_the_ceo_cut_and_revise_workflow_including_plan_and_owner_ask(self):
        rev1 = order_text("test -f built", title="Rebuild from current main")
        rev2 = order_text("test -f built", title="Second revision")
        self.use_ceo(
            "import json, sys\ndata = json.loads(sys.stdin.read().split('Quoted records:\\n', 1)[1])\n"
            f"if data['stall']['slug'].startswith('909-'): print(json.dumps(dict(decision='revise', reason='Join cap.', order={rev1!r})))\n"
            "elif not data.get('owner.json', {}).get('words'): print(json.dumps(dict(decision='ask', reason='Needs owner.', "
            "question='Approve second revision?', pick='Revise.', why_yours='Only the owner holds the upstream login.', "
            "kind='blocker', act='Sign in to the upstream registry')))\n"
            f"else: print(json.dumps(dict(decision='revise', reason='Approved.', order={rev2!r})))\n")
        slug, parent = self.commit_joins(909)
        self.commit_order("910-after.md", order_text("test -f built"))
        (self.repo / "plans").mkdir()
        (self.repo / "plans/work.md").write_text("# Work\n- orders/909-work.md — first\n- orders/910-after.md after 909 — next\n")
        self.commit_all("Plan with fourth join")
        self.tick("--worker", self.model("build"))
        self.wait_decision(parent, "revise")
        self.tick("--worker", self.model("build"))
        self.assertTrue((self.repo / f"orders/{slug}.cut").exists())
        self.assertTrue((self.repo / "orders/911-rebuild-from-current-main.md").exists())
        self.assertIn("after 911", (self.repo / "plans/work.md").read_text())
        for folder in ("waiting", "ready", "stalls"):
            self.assertFalse((self.repo / ".ceo" / folder / f"{slug}.json").exists(), folder)
        self.wait_done("911-rebuild-from-current-main")
        # Second-revision fourth join: CEO's owner ask survives ticks until answered, then revises.
        slug, parent = self.commit_joins(912, first_head="Revises: orders/900-old.md\n")
        self.tick("--worker", self.model("build"))
        self.wait_decision(parent, "ask")
        self.tick("--worker", self.model("build"))
        waiting = self.repo / ".ceo/waiting" / f"{slug}.json"
        self.assertTrue(waiting.exists(), "CEO ask on fourth join was cleared before the owner answered")
        self.assertIn(waiting, ceo.waiting_rows(self.repo))
        self.assertFalse((self.repo / ".ceo/stalls" / f"{slug}.json").exists())
        self.assertEqual(self.ceo("answer", slug, "answer", "--comment", "Approved.").returncode, 0)
        self.tick_while(lambda: any(ceo.read_json(p).get("order") == parent and ceo.read_json(p).get("decision") == "revise"
                                    for p in (self.repo / ".ceo/decisions").glob("*/applied.json")),
                        f"{parent} revise", "--worker", self.model("build"))
        self.tick("--worker", self.model("build"))
        self.assertTrue((self.repo / f"orders/{slug}.cut").exists())
        self.assertTrue((self.repo / "orders/913-second-revision.md").exists())
        self.wait_done("913-second-revision")

    def test_after_fourth_join_refusal_same_order_rounds_are_refused_and_second_chance_revises(self):
        base = order_text("test -f built")
        files = {"orders/915-work.md": base,
                 "orders/915-join-0000001.md": "ROUND: 1\nREPLACES: orders/915-work.md\n" + base,
                 "orders/915-round-2.md": "ROUND: 2\nREPLACES: orders/915-join-0000001.md\n" + base,
                 "orders/915-join-0000002.md": "ROUND: 2\nREPLACES: orders/915-round-2.md\n" + base,
                 "orders/915-join-0000003.md": "ROUND: 2\nREPLACES: orders/915-join-0000002.md\n" + base,
                 "orders/915-join-0000004.md": "ROUND: 2\nREPLACES: orders/915-join-0000003.md\n" + base}
        round_ans = json.dumps(dict(decision="round", reason="Try another round.", order=base))
        spared = {"result.json": dict(state="failed", reason=f"{ceo.WRITTEN_WRONG} bad", head="a" * 40), "lock.json": dict(base="a" * 40)}
        for slug, recs in (("915-join-0000004", None), ("915-join-0000004", spared), ("915-round-2", None)):
            entry, writes = ceo.ceo_decisions.transform(round_ans, files, dict(slug=slug, last_progress=0), 3, ceo.now(), recs)
            self.assertEqual((entry["decision"], set(writes)), ("ask", {"decisions.md"}), (slug, entry))
            self.assertIn("join 4 exceeds `join_cap` 3; revise or cut", entry["reason"])
        three = {k: v for k, v in files.items() if k != "orders/915-join-0000004.md"}
        allowed, writes = ceo.ceo_decisions.transform(round_ans, three, dict(slug="915-join-0000003", last_progress=0), 3, ceo.now())
        self.assertEqual(allowed["decision"], "round")
        self.assertIn("orders/915-round-3.md", writes)
        # Real tick: decider tries round first, gets refused on join_cap, then revises on its second chance.
        for path, text in files.items():
            self.commit_order(path[7:], text)
        count, revised = self.tmp / "attempts", order_text("test -f built", title="Revised after join cap")
        self.use_ceo(
            f"import json, pathlib, sys\nsys.stdin.read()\np = pathlib.Path({str(count)!r})\n"
            f"n = int(p.read_text()) + 1 if p.exists() else 1\np.write_text(str(n))\n"
            f"print({round_ans!r} if n == 1 else json.dumps(dict(decision='revise', reason='Revise.', order={revised!r})))\n")
        self.tick("--worker", self.model("build"))
        self.wait_decision("orders/915-join-0000004.md", "revise")
        self.assertEqual(count.read_text(), "2")
        self.tick("--worker", self.model("build"))
        self.assertFalse((self.repo / "orders/915-round-3.md").exists())
        self.assertTrue((self.repo / "orders/915-join-0000004.cut").exists())
        self.assertTrue((self.repo / "orders/916-revised-after-join-cap.md").exists())
        self.wait_done("916-revised-after-join-cap")
        # A hand-filed fix round under the same order number after a fourth join is also refused.
        _, parent = self.commit_joins(917)
        hand = "orders/917-round-2.md"
        self.commit_order("917-round-2.md", f"ROUND: 2\nREPLACES: {parent}\n" + base)
        snap = ceo.plan_snapshot(self.repo)
        self.assertEqual(snap["orders"][hand]["capped"], "join 4 exceeds `join_cap` 3")
        self.assertIn(hand, ceo.decide_plans(snap)["capped"])
        refused = self.ceo("run", hand, "--worker", self.model("build"))
        self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
        self.assertIn("join 4 exceeds `join_cap` 3", refused.stderr)


if __name__ == "__main__":
    unittest.main()
