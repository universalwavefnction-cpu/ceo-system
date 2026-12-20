"""Bug 219, rounds 2 and 3: a real tick clears a stop's question on an order cut, its marker read in the folder, the order still
filed or not, its family open or not, even asked after the cut was told; and on any round past round_cap, filed again or not.
A cut is the order its marker names, never a namesake's; origin's main as last fetched still tells it when a fetch fails; a
round filed only in the folder is read while orders run from origin."""
import json
import os
import shlex
import sys
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
import ceo
import ceo_train
import desk
from test_ceo import order_text
from test_tick import TickCase
TEXT = order_text("test -f built")
COUNTING = [{"claim": "Broken.", "command": "test -f fixed", "exit": 1, "counts": True}]
class Ended(TickCase):
    def setUp(self):
        super().setUp()
        with (self.repo / "ceo.toml").open("a") as config:
            config.write('ceo = ""\n')  # no CEO decides a held order: only the tick's own clearing is under test
        (self.repo / ".ceo").mkdir()  # wait_on writes .ceo/waiting, not .ceo
    def ask(self, *slugs):
        for slug in slugs:
            ceo.wait_on(self.repo, slug, dict(order=f"orders/{slug}.md", title=slug, question="Which direction should the build take?",
                                              decision=f"ask-{slug}", choices=ceo.DECIDE_CHOICES))
        self.assertEqual(self.owner(), set(slugs), "the questions do not reach the owner")
        return {slug: (self.repo / ".ceo" / "waiting" / f"{slug}.json").read_bytes() for slug in slugs}
    def owner(self):
        return {row["slug"] for row in desk.rows(self.repo) if row["state"] == "waiting"}
    def tick(self):
        done = self.idle_ceo("tick", "--worker", self.model("build"))
        self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)
        return (self.repo / "STATUS.md").read_text().partition(ceo.WAITING)[2].split("\n## ", 1)[0]
    def assert_cleared(self, waiting, gone, kept):
        for slug in gone:
            self.assertFalse((self.repo / ".ceo" / "waiting" / f"{slug}.json").exists(), f"{slug}: its question survived the tick")
            self.assertNotIn(f"ceo.py answer {slug} ", waiting, f"{slug}: the owner is still asked")
        self.assertEqual(self.owner(), set(kept), "the owner's rows")
        for slug, row in kept.items():
            self.assertEqual((self.repo / ".ceo" / "waiting" / f"{slug}.json").read_bytes(), row, f"{slug}: a live question changed")
            self.assertIn(f"ceo.py answer {slug} ", waiting, f"{slug}: a live question is no longer offered")
    def test_a_question_asked_after_its_cut_was_told_goes_on_a_moved_order_and_on_one_whose_family_runs_on(self):
        moved, marked, live = "001-moved", "002-marked", "004-live"
        for slug in (moved, marked, live):
            self.commit_order(f"{slug}.md", TEXT)
        self.commit_order("003-replacement.md", f"ROUND: 2\nREPLACES: orders/{marked}.md\n" + TEXT)
        self.git("mv", f"orders/{moved}.md", f"orders/{moved}.cut")  # no origin: orders run from the folder
        (self.repo / "orders" / f"{marked}.cut").write_text("Cut by the owner.\n")
        self.git("add", f"orders/{marked}.cut")
        self.git("commit", "-qm", "cut two orders")
        self.tick()  # tells each cut once
        told = {row.get("slug") for row in ceo.events(self.repo)[0] if row.get("event") == "cut"}
        self.assertEqual(told, {moved, marked}, "the first tick must tell both cuts")
        kept = self.ask(moved, marked, live)  # a CEO's answer that lands after the cut was told
        orders = ceo.plan_snapshot(self.repo)["orders"]
        self.assertNotIn(f"orders/{moved}.md", orders)
        self.assertTrue(orders[f"orders/{marked}.md"]["cut"])
        self.assertFalse(ceo.order_families(orders)[f"orders/{marked}.md"]["finished"], "the replacement must keep the family open")
        self.assert_cleared(self.tick(), (moved, marked), {live: kept[live]})
    def test_a_round_past_the_default_cap_loses_its_question_once_a_revision_replaces_it(self):
        old, live = "005-round-4", "008-live"
        self.commit_order("005-work.md", "ROUND: 3\n" + TEXT)
        self.commit_order(f"{old}.md", "ROUND: 4\nREPLACES: orders/005-work.md\n" + TEXT)
        self.commit_order("006-revised.md", f"REPLACES: orders/{old}.md\n" + TEXT)
        self.commit_order(f"{live}.md", "ROUND: 3\n" + TEXT)  # at the cap: its question still needs the owner
        kept = self.ask(old, live)
        orders = ceo.plan_snapshot(self.repo)["orders"]
        family = ceo.order_families(orders)[f"orders/{old}.md"]
        self.assertEqual((family["latest"], family["finished"]), ("orders/006-revised.md", False))
        self.assertEqual(orders[f"orders/{old}.md"]["capped"], "", "a superseded round is not its family's capped round")
        self.assertTrue(ceo.round_reason(self.repo, orders[f"orders/{old}.md"]["text"]), "round 4 must exceed the default round_cap")
        self.assert_cleared(self.tick(), (old,), {live: kept[live]})
    def origin(self):  # a bare origin, main pushed to it as it stands
        self.git("init", "-q", "--bare", "-b", "main", str(self.tmp / "origin.git"))
        self.git("remote", "add", "origin", str(self.tmp / "origin.git"))
        self.git("push", "-q", "origin", "HEAD:refs/heads/main")
    def test_a_namesakes_cut_keeps_the_live_orders_question_and_a_cut_ending_a_family_drops_its_earlier_rounds(self):
        live, namesake, early, latest = "003-tidy", "003-tidy-", "005-old", "005-old-redo"
        self.commit_order(f"{live}.md", "ROUND: 2\n" + TEXT)  # its family's latest round, the one that runs
        self.commit_order(f"{namesake}.md", TEXT)
        self.commit_order(f"{early}.md", TEXT)
        self.commit_order(f"{latest}.md", f"ROUND: 2\nREPLACES: orders/{early}.md\n" + TEXT)
        kept = self.ask(live, early)
        for stem in (namesake, latest):  # no origin: orders run from the folder
            (self.repo / "orders" / f"{stem}.cut").write_text("Cut by the owner.\n")
            self.git("add", f"orders/{stem}.cut")
        self.git("commit", "-qm", "cut a namesake and a family's latest round")
        self.assertEqual(ceo.slugify(namesake), live, "the cut must be on a distinct file of the same slug")
        self.assertTrue(ceo.order_active(self.repo, live), "the live order must still run")
        orders = ceo.plan_snapshot(self.repo)["orders"]
        self.assertFalse(orders[f"orders/{early}.md"]["cut"], "the earlier round is not cut itself")
        self.assertTrue(ceo.order_families(orders)[f"orders/{early}.md"]["finished"], "cutting its latest round ends the family")
        self.assert_cleared(self.tick(), (early,), {live: kept[live]})
        told = {row.get("slug") for row in ceo.events(self.repo)[0] if row.get("event") == "cut"}
        self.assertIn(live, told, "the namesake's cut is told under the shared slug")
        self.assert_cleared(self.tick(), (early,), {live: kept[live]})  # once told, still not the live order's cut
    def test_a_question_asked_after_a_tick_fetched_its_cut_goes_when_origin_cannot_be_reached_again(self):
        cut, live = "001-marked", "002-live"
        for slug in (cut, live):
            self.commit_order(f"{slug}.md", TEXT)
        self.origin()
        self.git("checkout", "-qb", "publisher")
        (self.repo / "orders" / f"{cut}.cut").write_text("Cut on origin.\n")  # beside its order, still filed there
        self.git("add", f"orders/{cut}.cut")
        self.git("commit", "-qm", "cut on origin")
        upstream = self.git("rev-parse", "HEAD")
        self.git("push", "-q", "origin", "HEAD:refs/heads/main")
        self.git("checkout", "-q", "main")
        self.tick()  # fetches the cut; the folder, with local changes, is not pulled
        self.assertEqual(self.git("rev-parse", "origin/main"), upstream, "the tick did not fetch the cut")
        self.assertFalse((self.repo / "orders" / f"{cut}.cut").exists(), "the cut must stay on origin alone")
        kept = self.ask(cut, live)  # a CEO's answer landing after that fetch
        self.git("remote", "set-url", "origin", str(self.tmp / "unavailable.git"))
        waiting = self.tick()
        self.assertIn("origin fetch failed", (self.repo / "STATUS.md").read_text())
        self.assertEqual(self.git("rev-parse", "origin/main"), upstream)
        self.assertFalse(ceo.order_active(self.repo, cut), "origin's main as last fetched holds the cut")
        self.assert_cleared(waiting, (cut,), {live: kept[live]})
    def test_a_round_past_the_cap_filed_in_the_folder_alone_loses_its_question_while_orders_run_from_origin(self):
        parent, local, live = "001-start", "001-start-round-5", "002-live"
        self.commit_order(f"{parent}.md", "ROUND: 3\n" + TEXT)
        self.commit_order(f"{live}.md", "ROUND: 3\n" + TEXT)  # at the default cap: its question still needs the owner
        self.origin()
        upstream = self.git("rev-parse", "HEAD")
        (self.repo / "orders" / f"{local}.md").write_text(f"ROUND: 5\nREPLACES: orders/{parent}.md\n" + TEXT)
        self.git("add", f"orders/{local}.md")  # filed, as git mv files a draft, and not yet committed
        self.assertTrue(ceo.round_reason(self.repo, (self.repo / "orders" / f"{local}.md").read_text()), "round 5 must exceed the cap")
        kept = self.ask(local, live)
        waiting = self.tick()
        self.assertIn("orders run from origin", (self.repo / "STATUS.md").read_text())
        self.assertEqual(self.git("rev-parse", "origin/main"), upstream)
        self.assertNotIn(f"orders/{local}.md", ceo.plan_snapshot(self.repo, upstream)["orders"], "origin must not hold the round")
        self.assert_cleared(waiting, (local,), {live: kept[live]})


class CapNoticeDecide(TickCase):
    def setUp(self):
        super().setUp()
        self.gates = []
        self.addCleanup(self._cleanup_children)

    def _cleanup_children(self):
        for gate in self.gates:
            gate.touch()
        self.wait_for(lambda: not any(ceo.held(p) for p in (self.repo / ".ceo" / "decisions").glob("*/launch")),
                      "deciders exited")
        self.wait_for(lambda: not any(ceo.held(p) for kind in ("run", "review")
                                      for p in (self.repo / ".ceo" / "locks").glob(f"*.{kind}")),
                      "runs and reviews exited")

    def make_order(self, slug, head=""):
        text = order_text("test -f built", title=f"Order {slug}")
        if head:
            text = text.replace("\n## Goal", f"\n{head}\n## Goal", 1)
        self.commit_order(f"{slug}.md", text)

    def mark_ready(self, slug, at):
        (self.repo / ".ceo" / "ready").mkdir(parents=True, exist_ok=True)
        ceo.write_json(self.repo / ".ceo" / "ready" / f"{slug}.json",
                       {"since": datetime.fromtimestamp(at, timezone.utc).isoformat(), "reason": ""})

    def write_run(self, slug, result, review=None, at=None):
        folder = self.run_dir(slug)
        folder.mkdir(parents=True, exist_ok=True)
        ceo.write_json(folder / "result.json", {"order": f"orders/{slug}.md", "title": slug, **result})
        if review is not None:
            ceo.write_json(folder / "review.json", review)
        if at is not None:
            for path in folder.glob("*.json"):
                os.utime(path, (at, at))
        self.mark_ready(slug, at or time.time())

    def snapshot(self):
        with patch.dict(os.environ, self.env):
            return ceo.stall_snapshot(self.repo, ceo.ready_times(self.repo))

    def install_decider(self, extra_toml="", gate_file=None):
        started = self.tmp / f"started-{len(self.gates)}"
        decider = self.tmp / f"decider-{len(self.gates)}.py"
        if gate_file is not None:
            self.gates.append(gate_file)
        wait_block = f"while not Path({str(gate_file)!r}).exists():\n    time.sleep(0.02)\n" if gate_file else ""
        decider.write_text(
            "import json, os, sys, time\nfrom pathlib import Path\n"
            'records = json.loads(sys.stdin.read().split("Quoted records:\\n", 1)[1])\n'
            'slug = records["stall"]["slug"]\n'
            f"Path({str(started)!r} + '-' + slug).write_text(str(os.getpid()))\n"
            + wait_block
            + 'print(json.dumps({"decision": "cut", "reason": f"Cut {slug} at once."}))\n'
        )
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write(f"stall_minutes = 45\n{extra_toml}")
            conf.write(f"ceo = {json.dumps(shlex.join([sys.executable, '-B', str(decider)]))}\n")
        self.git("add", "ceo.toml")
        self.git("commit", "-qm", "configure decider")
        return started

    def test_legacy_round_cap_notice_over_join_cap_replaces_silent_stall_and_wakes_decider_on_first_tick(self):
        gate, cdir = self.tmp / "release-legacy", self.repo / ".ceo"
        started = self.install_decider(gate_file=gate)
        prev = "001-work"
        self.make_order(prev)
        for count in range(1, ceo.JOIN_CAP + 1):
            parent, slug = prev, f"001-join-{count:07x}"
            self.make_order(slug, f"ROUND: {count + 1}\nREPLACES: orders/{parent}.md")
            prev = slug
        path, now = f"orders/{slug}.md", int(time.time())
        iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat()
        self.mark_ready(slug, now - 3000)
        ceo.record_stalls(self.repo, self.snapshot(), now - 200)
        stall = cdir / "stalls" / f"{slug}.json"
        old = ceo.read_json(stall)
        self.assertTrue(old)

        head = self.git("rev-parse", "main")
        review = {"verdict": "fails", "commit": head, "findings": COUNTING, "ended": iso(now)}
        self.write_run(slug, {"state": "done", "head": head}, review, at=now)
        ceo.event(self.repo, "failed", slug, "A counting finding failed replay.", at=review["ended"])
        self.make_order("001-join-0000000", f"ROUND: {ceo.JOIN_CAP + 1}\nREPLACES: orders/{parent}.md")
        legacy = f"`ROUND: {ceo.JOIN_CAP + 1}` exceeds `round_cap` 3"
        ceo.wait_on(self.repo, slug, {"order": path, "title": slug, "decision": f"round-cap-{slug}",
                                      "detail": legacy, "question": f"How should this stop proceed: {legacy}?"})
        orders = ceo.order_snapshot(self.repo)
        family = ceo.order_families(orders)[path]
        self.assertEqual(family["latest"], path)
        self.assertGreater(ceo.join_count(orders, family["members"]), ceo.JOIN_CAP)
        self.assertTrue(ceo_train.can_revise(orders, family, path, review))

        self.tick("--worker", self.model("build"), "--reviewer", self.model("clean"))
        self.assertFalse(any(row["revises"] == path for row in ceo.order_snapshot(self.repo).values()))
        self.assertFalse((cdir / "waiting" / f"{slug}.json").exists())
        self.assertIn(f": cannot revise {slug}: join {ceo.JOIN_CAP + 1} exceeds `join_cap` {ceo.JOIN_CAP}",
                      ceo.text_of(cdir / "tick.log"))
        current, status = ceo.read_json(stall), (self.repo / "STATUS.md").read_text()
        self.assertGreater(current.get("last_progress", 0), old["last_progress"])
        self.assertIn(ceo.stall_line(current), status)
        self.assertNotIn(ceo.stall_line(old), status)
        self.wait_for(lambda: Path(f"{started}-{slug}").exists(), "decider started on first tick")
        gate.touch()
        self.wait_for(lambda: (self.repo / f"orders/{slug}.cut").exists(), "legacy-noticed order cut")

    def test_stale_non_owner_cap_notice_on_non_join_over_join_cap_wakes_decider_while_live_ceo_ask_holds(self):
        gate, cdir = self.tmp / "release-stale-notice", self.repo / ".ceo"
        started = self.install_decider(extra_toml="round_cap = 2\n", gate_file=gate)
        # Non-join round 2 over join_cap with a stale non-64-hex legacy notice and an older silent stall.
        prev = "002-work"
        self.make_order(prev)
        for count in range(1, ceo.JOIN_CAP + 1):
            joined = f"002-join-{count:07x}"
            self.make_order(joined, f"ROUND: 1\nREPLACES: orders/{prev}.md")
            prev = joined
        slug, path = "002-round-2", "orders/002-round-2.md"
        self.make_order(slug, f"ROUND: 2\nREPLACES: orders/{prev}.md")
        # Live 64-hex CEO ask control on another over-join-cap order: must stay held and wake no decider.
        live_prev = "003-work"
        self.make_order(live_prev)
        for count in range(1, ceo.JOIN_CAP + 2):
            live_slug = f"003-join-{count:07x}"
            self.make_order(live_slug, f"ROUND: 1\nREPLACES: orders/{live_prev}.md")
            live_prev = live_slug
        live_path = f"orders/{live_slug}.md"

        now = int(time.time())
        iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat()
        self.mark_ready(slug, now - 3000)
        ceo.record_stalls(self.repo, self.snapshot(), now - 200)
        stall = cdir / "stalls" / f"{slug}.json"
        old = ceo.read_json(stall)
        self.assertTrue(old)

        head = self.git("rev-parse", "main")
        review = {"verdict": "fails", "commit": head, "findings": COUNTING, "ended": iso(now)}
        self.write_run(slug, {"state": "done", "head": head}, review, at=now)
        ceo.event(self.repo, "failed", slug, "A counting finding failed replay.", at=review["ended"])
        self.make_order(f"002-join-{ceo.JOIN_CAP + 1:07x}", f"ROUND: 1\nREPLACES: orders/{prev}.md")
        ceo.wait_on(self.repo, slug, {"order": path, "title": slug, "decision": "legacy-cap-notice",
                                      "detail": "`ROUND: 2` exceeds `round_cap` 1",
                                      "question": "How should this stop proceed: `ROUND: 2` exceeds `round_cap` 1?"})

        self.write_run(live_slug, {"state": "done", "head": head}, review, at=now)
        ceo.wait_on(self.repo, live_slug, {"order": live_path, "title": live_slug, "decision": "a" * 64,
                                           "detail": "Needs owner sign-in.", "question": "Please sign in?",
                                           "pick": "Cut it.", "why_yours": "Only the owner holds the login.",
                                           "kind": "blocker", "act": "Sign in to the build host"})

        self.tick("--worker", self.model("build"), "--reviewer", self.model("clean"))
        log = ceo.text_of(cdir / "tick.log")
        self.assertFalse((cdir / "waiting" / f"{slug}.json").exists())
        self.assertIn(f": cannot revise {slug}: join {ceo.JOIN_CAP + 1} exceeds `join_cap` {ceo.JOIN_CAP}", log)
        self.assertGreater(ceo.read_json(stall).get("last_progress", 0), old["last_progress"])
        self.wait_for(lambda: Path(f"{started}-{slug}").exists(), "decider started for non-join over join_cap")
        # The live 64-hex CEO ask control remains held without logging a refusal or stalling.
        self.assertTrue((cdir / "waiting" / f"{live_slug}.json").exists())
        self.assertNotIn(f": cannot revise {live_slug}:", log)
        self.assertFalse((cdir / "stalls" / f"{live_slug}.json").exists())
        gate.touch()
        self.wait_for(lambda: (self.repo / f"orders/{slug}.cut").exists(), "002-round-2 cut")
        self.assertFalse(Path(f"{started}-{live_slug}").exists())

    def test_legacy_round_cap_notice_within_join_cap_files_fix_round_on_first_tick(self):
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write('ceo = ""\n')
        self.make_order("004-work")
        slug = "004-join-0000001"
        path = f"orders/{slug}.md"
        self.make_order(slug, "ROUND: 4\nREPLACES: orders/004-work.md")
        now, head = int(time.time()), self.git("rev-parse", "main")
        iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat()
        review = {"verdict": "fails", "commit": head, "findings": COUNTING, "ended": iso(now)}
        self.write_run(slug, {"state": "done", "head": head}, review, at=now)
        ceo.wait_on(self.repo, slug, {"order": path, "title": slug, "decision": f"round-cap-{slug}",
                                      "detail": "`ROUND: 4` exceeds `round_cap` 3",
                                      "question": "How should this stop proceed: `ROUND: 4` exceeds `round_cap` 3?"})
        self.tick("--worker", self.model("build"), "--reviewer", self.model("clean"))
        self.assertFalse((self.repo / ".ceo" / "waiting" / f"{slug}.json").exists())
        self.assertTrue((self.repo / "orders" / "004-round-2.md").exists())


if __name__ == "__main__":
    unittest.main()
