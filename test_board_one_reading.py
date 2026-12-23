"""The board, and the tick's notice beside it, take plans, landings and records from one reading of one commit."""
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import board
import ceo
from test_ceo import order_text
from test_tick import TickCase

ONE = {"orders/001-first.md": order_text("test -f built", title="First"), "plans/first.md": "# First\n- orders/001-first.md\n",
       "intents/live.md": "# Live\n\n## Map\n### Before\n- plans/first.md\n"}

class OneReading(TickCase):
    def commit(self, files, message="more", at=None, where=None):
        where = where or self.repo
        for path, text in files.items():
            (where / path).parent.mkdir(parents=True, exist_ok=True)
            (where / path).write_text(text)
        self.git("-C", str(where), "add", "-A")
        dates = [] if at is None else ["--date", at]
        before = dict(self.env)
        try:
            self.env.update({"GIT_COMMITTER_DATE": at} if at else {})
            self.git("-C", str(where), "commit", "-qm", message, *dates)
        finally:
            self.env.clear()
            self.env.update(before)
        return self.git("-C", str(where), "rev-parse", "HEAD")

    def board(self):
        done = self.ceo("board", "--name", "scratch", "--host", "here")
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def record(self, slug, name="result.json", **row):
        self.run_dir(slug).mkdir(parents=True, exist_ok=True)
        ceo.write_json(self.run_dir(slug) / name, row)

    def during(self, when, act):
        """The board read while a stand-in git runs act, once, before its first call that when (a shell test) matches."""
        folder, fired = self.tmp / "standin", self.tmp / "fired"
        folder.mkdir()
        (folder / "git").write_text(f'#!/bin/sh\nfor last; do :; done\nif [ ! -e "{fired}" ] && {when}; then\n'
                                    f'    : > "{fired}"\n    {act}\nfi\nexec "{shutil.which("git")}" "$@"\n')
        (folder / "git").chmod(0o755)
        path, self.env["PATH"] = self.env["PATH"], os.pathsep.join([str(folder), self.env["PATH"]])
        try:
            found = self.board()
        finally:
            self.env["PATH"] = path
        self.assertTrue(fired.exists(), "the stand-in git never acted")
        return found

    def off_map(self):
        """The plans and intents STATUS.md says are off the map, as its lines stand."""
        lines = (self.repo / "STATUS.md").read_text().splitlines()
        return [dict(path=found[1], line=line[2:]) for line in lines if (found := ceo.UNMAPPED.fullmatch(line))]

    def listed(self):
        """The plans the tick's notice says, read from a real pass and again from the board after it."""
        self.idle_tick()
        lines = (self.repo / "STATUS.md").read_text().splitlines()
        found = {one["path"]: one["line"] for one in self.off_map()}
        self.assertEqual(sorted("- " + line for line in found.values()),
                         sorted(line for line in lines if " no open intent names it: " in line))
        return found

    def cloned(self):
        """An origin holding what the folder holds, and a second clone of it."""
        origin, other = self.tmp / "origin.git", self.tmp / "other"
        self.git("init", "-q", "--bare", "-b", "main", str(origin))
        self.git("remote", "add", "origin", str(origin))
        self.git("push", "-q", "origin", "main")
        self.git("clone", "-q", str(origin), str(other))
        return other

    def test_a_landing_is_read_against_the_commit_read_while_a_fetch_moves_origin(self):
        self.commit(ONE)
        other = self.cloned()
        new = self.commit({"intents/live.md": ONE["intents/live.md"].replace("Before", "After"), "built": ""}, where=other)
        self.git("fetch", "-q", str(other), "main")
        self.record("001-first", order="orders/001-first.md", state="done", merged=new)
        reading = lambda found: (found["maps"][0]["stages"][0]["title"], found["maps"][0]["stages"][0]["orders"][0]["state"],
                                 found["wave"]["orders"][0]["merged"])
        self.git("update-ref", "refs/remotes/origin/main", "main")
        before = reading(self.board())
        self.assertEqual((before[0], before[2]), ("Before", False))
        found = self.during('[ "$1" = ls-tree ] && [ "$last" = plans/ ]', f'git update-ref refs/remotes/origin/main {new}')
        self.assertEqual(reading(found), before)
        self.assertEqual(reading(self.board()), ("After", "landed", True))

    def test_a_landing_on_the_folders_main_alone_counts(self):
        self.commit(ONE)
        self.cloned()
        self.record("001-first", order="orders/001-first.md", state="done", merged=self.commit({"built": ""}))
        self.assertTrue(self.board()["wave"]["orders"][0]["merged"])

    def test_a_landing_reads_the_folders_main_once_while_it_moves_between_two_orders(self):
        self.commit({**ONE, "orders/002-second.md": order_text("test -f built", title="Second"),
                     "plans/first.md": ONE["plans/first.md"] + "- orders/002-second.md\n"})
        self.cloned()
        for at, slug in enumerate(("001-first", "002-second")):
            tip = self.git("commit-tree", "main^{tree}", "-p", tip if at else "main", "-m", slug)
            self.record(slug, order=f"orders/{slug}.md", state="done", merged=tip)
        reading = lambda found: [one["merged"] for one in found["wave"]["orders"]]
        self.assertEqual(reading(self.during('[ "$1" = merge-base ]', f"git update-ref refs/heads/main {tip}")), [False, False])
        self.assertEqual(reading(self.board()), [True, True])

    def test_a_landing_reads_one_main_with_no_origin_while_it_moves_back(self):
        self.commit(ONE)
        base = self.git("rev-parse", "main")
        landed = self.git("commit-tree", "main^{tree}", "-p", "main", "-m", "Land")
        self.git("update-ref", "refs/heads/main", landed)
        self.record("001-first", order="orders/001-first.md", state="done", merged=landed)
        reading = lambda found: (found["main"], found["wave"]["orders"][0]["merged"])
        found = self.during('[ "$1" = ls-tree ]', f"git update-ref refs/heads/main {base}")
        self.assertEqual(reading(found), (landed, True))
        self.git("update-ref", "refs/heads/main", landed)
        (self.tmp / "fired").unlink()
        shutil.rmtree(self.tmp / "standin")
        found = self.during('[ "$1" = for-each-ref ] && [ "$last" = refs/remotes/origin/main ]',
                            f"git update-ref refs/heads/main {base}")
        self.assertEqual(reading(found), (base, False))
        self.assertEqual(reading(self.board()), (base, False))

    def test_a_first_parent_merge_dates_a_plan_whatever_the_log_settings(self):
        self.commit({"plans/root.md": "# Root\n"}, at="2026-10-01T12:00:00+00:00")
        self.git("checkout", "-q", "-b", "side")
        self.commit(ONE, at="2026-10-02T12:00:00+00:00")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", "join", "side")
        self.git("commit", "-q", "--amend", "--no-edit")
        merged = int(self.git("log", "-1", "--format=%ct"))
        for key, value in (("log.diffMerges", "off"), ("log.follow", "true"), ("log.showRoot", "false")):
            self.git("config", key, value)
        filed = ceo.added(self.repo, "main", "plans")
        self.assertEqual(filed.get("plans/first.md"), merged)
        self.assertTrue(filed.get("plans/root.md"), filed)
        self.assertEqual(datetime.fromisoformat(self.board()["wave"]["plans"][0]["filed"]).timestamp(), merged)

    def test_a_first_parent_signed_merge_dates_a_plan_though_the_log_shows_signatures(self):
        key = self.tmp / "key"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True, capture_output=True)
        (self.tmp / "signers").write_text("a@example.invalid " + key.with_suffix(".pub").read_text())
        for name, value in (("gpg.format", "ssh"), ("gpg.ssh.allowedSignersFile", str(self.tmp / "signers")),
                            ("user.signingkey", str(key)), ("log.showSignature", "true")):
            self.git("config", name, value)
        self.commit({"before": ""})
        self.git("checkout", "-q", "-b", "side")
        self.commit(ONE, at="2026-10-02T12:00:00+00:00")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "-S", "--no-ff", "-m", "join", "side")
        merged = int(self.git("log", "-1", "--no-show-signature", "--format=%ct"))
        self.record("001-first", order="orders/001-first.md", state="done", merged=self.git("rev-parse", "main"))
        wave = self.board()["wave"]
        for at in (wave["plans"][0]["filed"], wave["orders"][0]["merged_at"]):
            self.assertEqual(datetime.fromisoformat(at).timestamp(), merged)

    def test_a_first_parent_line_dates_a_plan_a_side_branch_also_added(self):
        day = "2026-10-0{}T12:00:00+00:00".format
        self.commit({"intents/live.md": ONE["intents/live.md"], "orders/001-first.md": ONE["orders/001-first.md"],
                     "orders/002-second.md": order_text("test -f built", title="Second")}, at=day(1))
        self.git("branch", "side")
        self.commit({"plans/first.md": ONE["plans/first.md"]}, at=day(2))
        self.git("checkout", "-q", "side")
        self.commit({"plans/first.md": "# Theirs\n- orders/001-first.md\n", "plans/second.md": "# Second\n- orders/002-second.md\n"},
                    at=day(3))
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "--no-commit", "-X", "ours", "side")
        (self.repo / "plans/first.md").write_text(ONE["plans/first.md"])
        self.commit({}, "join", at=day(4))
        self.assertEqual({one["plan"]: datetime.fromisoformat(one["filed"]).astimezone(timezone.utc).day
                          for one in self.board()["wave"]["plans"]}, {"plans/first.md": 2, "plans/second.md": 4})

    def test_off_the_map_an_uncommitted_plan_is_not_said(self):
        loose = {"orders/002-loose.md": order_text("test -f built", title="Loose"), "plans/loose.md": "# L\n- orders/002-loose.md\n"}
        self.commit({**ONE, **loose})
        (self.repo / "plans/unfiled.md").write_text("# Unfiled\n- orders/001-first.md\n")
        (self.repo / "orders/002-loose.cut").write_text("a cut not yet committed\n")
        self.assertEqual(list(self.listed()), ["plans/loose.md"])
        self.assertFalse(any(one["plan"] == "plans/unfiled.md" for one in self.board()["wave"]["every"]))

    def test_off_the_map_a_plan_on_the_cached_origin_is_said_after_a_failed_fetch(self):
        self.commit(ONE)
        other = self.cloned()
        self.commit({"orders/002-off.md": order_text("test -f built", title="Off"), "plans/off.md": "# O\n- orders/002-off.md\n"},
                    where=other)
        self.git("-C", str(other), "push", "-q", "origin", "main")
        self.git("fetch", "-q", "origin")
        self.git("remote", "set-url", "origin", str(self.tmp / "gone"))
        self.assertEqual(list(self.listed()), ["plans/off.md"])

    def test_off_the_map_a_name_with_a_space_is_said_though_the_map_holds_it(self):
        name = "plans/release notes.md"
        self.commit({"orders/001-first.md": ONE["orders/001-first.md"], name: ONE["plans/first.md"],
                     "intents/live.md": ONE["intents/live.md"].replace("plans/first.md", name)})
        found = self.listed()
        self.assertEqual(list(found), [name])
        self.assertIn("rename it", found[name])

    def test_records_once_a_record_rewritten_between_two_reads_changes_no_standing(self):
        self.commit({**ONE, "orders/001-round-2.md": "ROUND: 2\nREPLACES: orders/001-first.md\n" + order_text("true"),
                     "orders/001-round-2.cut": "Cut.\n"})
        head = self.git("rev-parse", "HEAD")
        row = dict(order="orders/001-first.md", state="done", head=head, pr=1)
        self.record("001-first", **row)
        self.record("001-first", "review.json", verdict="survives", commit=head)
        self.record("001-first", "next.json", **row, attention="its pull request was closed unmerged")
        before = self.board()
        folder = self.run_dir("001-first")
        found = self.during('[ "$1" = log ] && [ "$last" = plans/ ]', f'mv "{folder}/next.json" "{folder}/result.json"')
        for key in ("wave", "maps", "on_top"):
            self.assertEqual(found[key], before[key], key)
        self.assertNotEqual(self.board()["wave"], before["wave"], "the record never mattered to the reading")

    def test_records_once_the_status_rows_take_the_version_the_wave_took(self):
        row = dict(order="orders/001-first.md", state="done", head=self.commit(ONE))
        self.record("001-first", **row)
        self.record("001-first", "next.json", **row, merged=row["head"])
        reading = lambda found: (found["wave"]["orders"][0]["merged"], found["status"]["rows"][0]["detail"] == "merged into main")
        folder = self.run_dir("001-first")
        found = self.during('[ "$1" = log ] && [ "$last" = plans/ ]', f'mv "{folder}/next.json" "{folder}/result.json"')
        self.assertEqual(reading(found), (False, False))
        self.assertEqual(reading(self.board()), (True, True))

    def test_records_once_a_review_that_comes_or_breaks_is_one_version(self):
        path, read = self.tmp / "review.json", ceo.once()
        self.assertEqual((read(path), read.there(path)), ({}, False))
        path.write_text("{}")
        self.assertEqual((read(path, None), read.there(path)), (None, False))
        self.assertEqual((ceo.once()(path, None), ceo.once().there(path)), ({}, True))
        path.write_text("not a record")
        read = ceo.once()
        self.assertEqual((read(path, None), read(path), read.there(path)), (None, {}, True))

    def test_records_once_each_run_record_is_opened_once_a_wave_with_its_run_at_work(self):
        self.commit(ONE)
        self.record("001-first", order="orders/001-first.md", state="done", merged=self.git("rev-parse", "main"))
        self.record("001-first", "review.json", verdict="survives")
        (self.repo / ".ceo/locks").mkdir(exist_ok=True)
        for kind in ("run", "review"):
            (self.repo / f".ceo/locks/001-first.{kind}").touch()
        opened, real = [], Path.open
        with patch.dict(os.environ, self.env, clear=True), patch.object(
                Path, "open", lambda path, *args, **kw: (opened.append(path.name), real(path, *args, **kw))[1]):
            [row] = board.wave(self.repo, main=self.git("rev-parse", "main"))["orders"]
        self.assertTrue(row["merged"], row)
        self.assertEqual([opened.count(name) for name in ("result.json", "review.json")], [1, 1])

    def lose(self, path):
        oid = self.git("rev-parse", f"main:{path}")
        (self.repo / ".git" / "objects" / oid[:2] / oid[2:]).unlink()

    def reads(self):
        source = self.git("rev-parse", "main")
        snapshot = ceo.plan_snapshot(self.repo, source, {}, False)
        return source, snapshot, ceo.decide_plans(snapshot)

    def test_an_unreadable_blob_of_a_plan_leaves_it_filed_and_starts_no_order_it_may_list(self):
        self.commit({**ONE, "orders/002-second.md": order_text("test -f built", title="Second"),
                     "plans/lost.md": "# Lost\n- orders/002-second.md after 001\n"})
        self.lose("plans/lost.md")
        self.assertEqual({one["plan"]: one["orders"] for one in self.board()["wave"]["every"]},
                         {"plans/first.md": 1, "plans/lost.md": 0})
        found = {one["plan"]: one.get("error") for one in self.board()["wave"]["every"]}
        self.assertEqual(found, {"plans/first.md": None, "plans/lost.md": "its blob cannot be read"})
        _, snapshot, decision = self.reads()
        self.assertEqual((snapshot["plans"]["plans/lost.md"]["error"], decision["start"], decision["alone"], decision["invalid"]),
                         ("its blob cannot be read", ["orders/001-first.md"], [], ["orders/002-second.md"]))
        self.assertIn("`plans/lost.md` may list it", snapshot["orders"]["orders/002-second.md"]["invalid"])

    def test_an_unreadable_blob_of_an_order_cannot_start_nor_can_its_rounds(self):
        self.commit({**ONE, "orders/002-other.md": order_text("test -f built", title="Other"),
                     "orders/002-round-2.md": "ROUND: 2\nREPLACES: orders/002-other.md\n" + order_text("true")})
        self.lose("orders/002-round-2.md")
        self.assertEqual([(one["plan"], one["orders"]) for one in self.board()["wave"]["every"]], [("plans/first.md", 1)])
        source, snapshot, decision = self.reads()
        self.assertEqual((decision["start"], decision["alone"]), (["orders/001-first.md"], []))
        self.assertEqual([snapshot["orders"][f"orders/{name}.md"]["invalid"] for name in ("002-round-2", "002-other")],
                         ["its blob cannot be read", "its order family's `orders/002-round-2.md`: its blob cannot be read"])
        for slug in ("002-round-2", "002-other"):
            self.assertFalse(ceo.order_active(self.repo, slug, source), slug)
        self.assertTrue(ceo.order_active(self.repo, "001-first", source))
        with self.assertRaises(ceo.Refused):
            ceo.order_bytes(self.repo, self.repo / "orders/002-round-2.md", source, {})

    def test_an_unreadable_blob_a_filtered_clone_never_fetched_costs_only_its_plan(self):
        self.commit(ONE)
        other = self.cloned()
        self.git("-C", str(self.tmp / "origin.git"), "config", "uploadpack.allowFilter", "true")
        self.git("config", "remote.origin.promisor", "true")
        self.git("config", "remote.origin.partialclonefilter", "blob:none")
        self.commit({"plans/lost.md": "# Lost\n- orders/001-first.md\n"}, where=other)
        self.git("-C", str(other), "push", "-q", "origin", "main")
        self.git("remote", "set-url", "origin", (self.tmp / "origin.git").as_uri())
        self.git("fetch", "-q", "origin")
        self.git("remote", "set-url", "origin", str(self.tmp / "gone"))
        oid = self.git("rev-parse", "refs/remotes/origin/main:plans/lost.md")
        self.assertIn(f"?{oid}", self.git("rev-list", "--objects", "--missing=print", "refs/remotes/origin/main").splitlines())
        self.assertEqual({one["plan"]: one["orders"] for one in self.board()["wave"]["every"]},
                         {"plans/first.md": 1, "plans/lost.md": 0})


    def test_both_tips_are_one_reading_though_both_mains_move_between_two_reads(self):
        base = self.commit({**ONE, "orders/002-second.md": ONE["orders/001-first.md"],
                            "plans/first.md": ONE["plans/first.md"] + "- orders/002-second.md\n"})
        self.git("update-ref", "refs/remotes/origin/main", base)
        local = self.git("commit-tree", f"{base}^{{tree}}", "-p", base, "-m", "Local landing")
        origin = self.git("commit-tree", f"{base}^{{tree}}", "-p", base, "-m", "Origin landing")
        self.record("001-first", order="orders/001-first.md", state="done", merged=local)
        self.record("002-second", order="orders/002-second.md", state="done", merged=origin)
        reading = lambda found: (found["main"], *(one["merged"] for one in found["wave"]["orders"]))
        real, fired, folder = shutil.which("git"), self.tmp / "fired", self.tmp / "standin"
        folder.mkdir()
        (folder / "git").write_text(  # after the first read of the folder's main, both mains move
            f'#!/bin/sh\nfor last; do :; done\nif [ ! -e "{fired}" ] && {{ [ "$1" = for-each-ref ] || {{ [ "$1" = rev-parse ] && '
            f'[ "$last" = "refs/heads/main^{{commit}}" ]; }}; }}; then\n    "{real}" "$@"; done=$?\n    : > "{fired}"\n'
            f'    "{real}" update-ref refs/heads/main {local} && "{real}" update-ref refs/remotes/origin/main {origin}\n'
            f'    exit $done\nfi\nexec "{real}" "$@"\n')
        (folder / "git").chmod(0o755)
        path, self.env["PATH"] = self.env["PATH"], os.pathsep.join([str(folder), self.env["PATH"]])
        try:
            found = reading(self.board())
        finally:
            self.env["PATH"] = path
        self.assertTrue(fired.exists(), "the stand-in git never acted")
        self.assertIn(found, [(base, False, False), (origin, True, True)])
        self.assertEqual(reading(self.board()), (origin, True, True))

    def test_a_cut_over_a_receipt_no_main_holds_is_counted_cut(self):
        base = self.commit(ONE)
        merge = self.git("commit-tree", f"{base}^{{tree}}", "-p", base, "-m", "Land the order")
        self.record("001-first", order="orders/001-first.md", state="done", merged=merge)
        tip = self.commit({"orders/001-first.cut": "Cut the order\n"})
        found = self.board()
        [wave], [stage] = found["wave"]["orders"], found["maps"][0]["stages"]
        self.assertEqual(found["main"], tip)
        self.assertEqual((wave["merged"], wave["cut"], stage["plans"][0]["cut"], stage["orders"][0]["state"]),
                         (False, True, 1, "cut"))

    def test_cut_markers_of_the_status_rows_are_the_commit_reads(self):
        self.commit(ONE)
        self.record("001-first", order="orders/001-first.md", state="failed")
        reading = lambda found: (found["wave"]["orders"][0]["cut"], found["status"]["rows"][0]["detail"].startswith("cut;"))
        (self.repo / "orders/001-first.cut").write_text("Draft cut\n")
        self.assertEqual(reading(self.board()), (False, False))
        self.git("add", "orders/001-first.cut")
        self.git("commit", "-qm", "Cut")
        self.assertEqual(reading(self.board()), (True, True))

    def test_waiting_once_the_off_map_notice_reads_each_record_once_a_pass(self):
        alpha, beta = "plans/alpha.md", "plans/beta.md"
        self.commit({**ONE, alpha: "# Alpha\n- orders/001-first.md\n", beta: "# Beta\n- orders/001-first.md\n"})
        waiting = self.repo / ".ceo/waiting/001-first.json"
        waiting.parent.mkdir(parents=True)
        waiting.write_text("{}")
        following = waiting.with_suffix(".next")
        following.write_text('{"choices": [{"pick": "yes", "text": "Approve", "ask": false}], "asks_owner": true}')
        seen = ceo.open_intents(self.repo)
        snap, opened = ceo.plan_snapshot(self.repo, seen[0]), Path.open

        def opening(path, *args, **kwargs):  # the record is replaced once it was first opened
            stream = opened(path, *args, **kwargs)
            if path == waiting and following.exists():
                following.replace(waiting)
            return stream
        with patch.object(Path, "open", opening):
            found = sorted(plan for plan, _ in ceo.unmapped(self.repo, snap, seen))
        self.assertEqual(found, [alpha, beta], "the notice read a record its snapshot had read")

    def test_a_submodule_filed_as_a_plan_is_dated_whatever_the_submodule_settings(self):
        child, plan = self.tmp / "child", "plans/module.md"
        child.mkdir()
        self.git("-C", str(child), "init", "-qb", "main")
        self.git("-C", str(child), "commit", "-qm", "Submodule commit", "--allow-empty")
        self.git("-c", "protocol.file.allow=always", "submodule", "add", "-q", str(child), plan)
        self.commit({"intents/live.md": f"# Live\n\n## Map\n### Stage\n- {plan}\n"}, "File the plan")
        at = int(self.git("log", "-1", "--format=%ct", "main"))
        self.git("config", "diff.ignoreSubmodules", "all")
        [row] = self.board()["wave"]["plans"]
        self.assertEqual((row["plan"], datetime.fromisoformat(row["filed"]).timestamp()), (plan, at))


    def test_a_hand_landing_outlasts_a_later_rounds_cut(self):
        self.commit({**ONE, "orders/001-round-2.md": "ROUND: 2\nREPLACES: orders/001-first.md\n" + ONE["orders/001-first.md"]})
        (self.repo / ".ceo/landed-by-hand").mkdir(parents=True)
        (self.repo / ".ceo/landed-by-hand/001-first").touch()
        self.commit({"orders/001-round-2.cut": "Retire the unused later attempt.\n"})
        [stage] = self.board()["maps"][0]["stages"]
        [plan], [row] = stage["plans"], stage["orders"]
        self.assertEqual((plan["landed"], plan["cut"], row["state"]), (1, 0, "landed"))

    def test_no_tip_at_the_one_reading_is_no_tip_though_origin_appears_after_it(self):
        tip = self.commit(ONE)
        self.git("branch", "-m", "work")
        self.record("001-first", order="orders/001-first.md", state="done", merged=tip)
        during = self.during('[ "$1" = for-each-ref ] && [ "$last" = refs/remotes/origin/main ]',
                             f'git "$@" || exit $?\n    git update-ref refs/remotes/origin/main {tip}\n    exit $?')
        self.assertEqual((during["main"], during["wave"]["orders"][0]["merged"]), ("", False))

    def test_an_annotated_tag_at_origin_main_is_read_as_its_commit(self):
        base = self.commit(ONE)
        tip = self.commit({"next": "the next commit"})
        self.git("tag", "-a", "next-main", "-m", "Tag the next commit", tip)
        self.git("update-ref", "refs/heads/main", base, tip)
        self.git("update-ref", "refs/remotes/origin/main", self.git("rev-parse", "refs/tags/next-main"))
        self.assertEqual(self.board()["main"], tip)

    def test_waiting_once_the_notice_shares_the_snapshots_reading_of_each_record(self):
        main = self.commit({**ONE, "plans/extra.md": "# Extra\n- orders/001-first.md\n"})
        waiting = self.repo / ".ceo/waiting/001-first.json"
        waiting.parent.mkdir(parents=True)
        waiting.write_text(json.dumps({"asks_owner": True, "choices": [{"pick": "yes", "text": "Approve"}]}))
        (self.repo / ".ceo/login.json").write_text(json.dumps({"*": [time.time(), "test login unavailable"]}))
        self.record("001-first", "next.json", order="orders/001-first.md", state="done", merged=main)
        self.tick()
        done = subprocess.run([sys.executable, "-B", "-c", """if 1:
            from pathlib import Path
            from unittest.mock import patch
            import ceo, ceo_tick
            waiting, following = Path.cwd() / ".ceo/waiting/001-first.json", Path.cwd() / ".ceo/runs/001-first/next.json"
            real_open, read_tips, late = Path.open, ceo_tick.open_intents, []
            def read(repo):
                seen = read_tips(repo)
                late.append(1)
                return seen
            def opening(path, *args, **kwargs):
                stream = real_open(path, *args, **kwargs)
                if late and path == waiting and following.exists():  # the run lands and its question clears mid-pass
                    following.replace(following.with_name("result.json"))
                    waiting.unlink()
                return stream
            with patch.object(ceo_tick, "open_intents", read), patch.object(Path, "open", opening):
                raise SystemExit(ceo.main(["tick"]))
            """], cwd=self.repo, env=dict(self.env, PYTHONPATH=str(Path(__file__).resolve().parent)),
            capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse(waiting.exists())
        self.assertEqual(self.off_map(), [])

    def test_a_status_row_says_merged_only_while_a_main_read_holds_the_merge(self):
        base = self.commit(ONE)
        landed = self.commit({"built": ""}, "Land the order")
        self.record("001-first", order="orders/001-first.md", state="done", merged=landed)
        self.assertEqual(self.board()["status"]["rows"][0]["detail"], "merged into main")
        self.git("update-ref", "refs/heads/main", base, landed)
        found = self.board()
        self.assertEqual((found["main"], found["wave"]["orders"][0]["merged"]), (base, False))
        self.assertNotEqual(found["status"]["rows"][0]["detail"], "merged into main")

    def test_an_annotated_tag_of_a_tree_at_origin_main_leaves_the_folders_main(self):
        local = self.commit(ONE)
        self.git("tag", "-a", "published-tree", "-m", "Tag a tree", self.git("rev-parse", f"{local}^{{tree}}"))
        self.git("update-ref", "refs/remotes/origin/main", "refs/tags/published-tree")
        self.assertEqual(self.board()["main"], local)

    def test_swept_once_the_notice_takes_the_snapshots_reading_of_a_sweep_mid_pass(self):
        base = self.commit({**ONE, "plans/alpha.md": "# Alpha\n- orders/001-first.md\n", "plans/beta.md": "# Beta\n- orders/001-first.md\n"})
        landed = self.git("commit-tree", f"{base}^{{tree}}", "-p", base, "-m", "Land the order")
        self.record("001-first", order="orders/001-first.md", state="done", merged=landed, cleared="2026-10-01T10:00:00+00:00")
        (self.repo / ".ceo/login.json").write_text(json.dumps({"*": [time.time(), "test login unavailable"]}))
        self.tick()
        done = subprocess.run([sys.executable, "-B", "-c", """if 1:
            import subprocess, sys
            from pathlib import Path
            from unittest.mock import patch
            import ceo, ceo_tick
            from test_sweep import age
            marker, exists, read = Path.cwd() / ".ceo/swept/001-first", Path.exists, ceo_tick.unmapped
            def sweeping(path):  # the receipt is swept after the snapshot read it, before the notice asks
                present = exists(path)
                if path == marker and not present:
                    subprocess.run(["git", "update-ref", "refs/heads/main", sys.argv[1], sys.argv[2]], check=True)
                    age(marker.parent.parent)
                    subprocess.run([sys.executable, "-B", ceo.__file__, "sweep"], check=True, capture_output=True)
                return present
            def during(*args, **kwargs):
                with patch.object(Path, "exists", sweeping):
                    yield from read(*args, **kwargs)
            with patch.object(ceo_tick, "unmapped", during):
                raise SystemExit(ceo.main(["tick"]))
            """, landed, base], cwd=self.repo, env=dict(self.env, PYTHONPATH=str(Path(__file__).resolve().parent)),
            capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(sorted(one["path"] for one in self.off_map()), ["plans/alpha.md", "plans/beta.md"])

if __name__ == "__main__":
    unittest.main()
