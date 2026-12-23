"""The status end to end: two repositories carried through the tick with real
git, real processes and real files; only the model is replaced, by the stub of test_tick, and GitHub,
by the fake gh of test_door. The waiting order is written as order 9's run writes it, for that run is not
in the kernel yet."""
import contextlib
import errno
import io
import json
import os
import pty
import re
import signal
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import ceo_base
from ceo import held, order_active, read_json
from test_bug_door import gone
from test_ceo import order_text
from test_door import DoorCase
from test_tick import CEO

MOCKS = ["A dark sheet with large type", "A light sheet with small type"]


class DeskCase(DoorCase):
    def setUp(self):
        super().setUp()
        self.home = Path(self.env["CEO_HOME"])

    def beta(self):
        """A second repository, without origin, listed by its own tick."""
        beta = self.tmp / "beta"
        (beta / "orders").mkdir(parents=True)
        (beta / ".gitignore").write_text(".ceo/\n")
        # Host resources and the night are outside this scene, as in TickCase.
        (beta / "ceo.toml").write_text('disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\nrecheck_wait = 0\nnight = ""\ncleaner = ""\n')
        (beta / "orders" / "060-building.md").write_text(order_text("test -f built", title="A long build"))  # filed
        for step in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-qm", "an order"]):
            subprocess.run(["git", *step], cwd=beta, env=self.env, check=True, capture_output=True)
        return beta

    def ceo_in(self, repo, *args):
        done = subprocess.run([sys.executable, str(CEO), *args], cwd=repo, env=self.env,
                              capture_output=True, encoding="utf-8", timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def waiting(self, repo, slug="061-pick"):
        """A run of mocks from before mocks left the kernel, still waiting for the owner's pick, as its run wrote it."""
        ceo, mocks = repo / ".ceo", []
        for number, line in enumerate(MOCKS, 1):
            preview = Path(".ceo", "wt", slug, f"preview-{number}.html")
            (repo / preview).parent.mkdir(parents=True, exist_ok=True)
            (repo / preview).write_text(f"<p>mock {number}</p>\n")
            mocks.append({"spin": number, "line": line, "branch": f"order/{slug}", "head": "0" * 40,
                          "preview": str(preview)})
        (ceo / "runs" / slug).mkdir(parents=True)
        (ceo / "waiting").mkdir(exist_ok=True)
        record = {"order": f"orders/{slug}.md", "title": "The page of the shop"}
        (ceo / "runs" / slug / "result.json").write_text(json.dumps(
            {**record, "state": "waiting", "mocks": [{**one, "finished": True} for one in mocks],
             "started": "2026-10-08T09:00:00+00:00", "ended": "2026-10-08T09:30:00+00:00"}))
        (ceo / "waiting" / f"{slug}.json").write_text(json.dumps(
            {**record, "spins": mocks, "question": "Which mock do you pick?", "detail": "2 mocks wait for your pick"}))

    def finish_beta(self, beta):
        """Let the waiting run finish before the scratch folder is removed."""
        self.release.touch()
        lock = beta / ".ceo" / "locks" / "060-building.run"
        result = beta / ".ceo" / "runs" / "060-building" / "result.json"
        self.wait_for(lambda: result.exists() and not held(lock), "beta's run finished", timeout=60)
        groups = {int(lock.read_text()), *read_json(lock.with_suffix(".json")).get("groups", [])}
        self.wait_for(lambda: all(map(gone, groups)), "beta's processes ended", timeout=60)

    def world(self):
        """Here, one order merged and one failed then cut; in beta, one building and one waiting."""
        for slug, done_when, title in (("050-merged", "test -f 050-merged.txt", "A merged order"),
                                       ("051-failing", "test -f never.txt", "A failing order")):
            (self.repo / "orders" / f"{slug}.md").write_text(order_text(done_when, title=title))
        self.commit_all("two orders filed")
        work = ("--worker", self.model("own"), "--reviewer", self.model("clean"))
        self.tick_while(lambda: "cleared" in read_json(self.run_dir("050-merged") / "result.json")
                        and (self.run_dir("051-failing") / "result.json").exists(),
                        "one merged, one failed", *work)
        self.wait_for(lambda: not held(self.repo / ".ceo" / "locks" / "door.lock"), "the door ended")
        (self.repo / "orders" / "051-failing.cut").touch()  # cut on the owner's word
        self.tick(*work)
        self.tick(*work)  # a second pass tells the cut no second time
        self.assertFalse((self.run_dir("050-merged") / "vision.json").exists())
        beta = self.beta()
        self.addCleanup(self.finish_beta, beta)
        self.ceo_in(beta, "tick", "--worker", self.model("wait", str(self.tmp / "began"),
                                                        str(self.release)))
        self.wait_for((self.tmp / "began-060-building").exists, "beta's worker started")
        self.waiting(beta)
        return beta


class Desk(DeskCase):
    def test_two_repositories_reach_status(self):
        beta = self.world()
        rows = {row["slug"]: row for repo in (self.repo, beta)
                for row in json.loads(self.ceo_in(repo, "status", "--json"))["rows"]}
        self.assertEqual({slug: (row["state"], row["detail"]) for slug, row in rows.items()}, {
            "050-merged": ("finished", "merged into main"),
            "051-failing": ("finished", "cut; no more work goes into it"),
            "060-building": ("in progress", "a worker is building it"),
            "061-pick": ("needs attention", "mocks left the kernel, so its pick is taken no more: cut it")})
        self.assertEqual(rows["050-merged"]["sentence"], "A merged order.")
        self.assertNotIn("choices", rows["061-pick"], "an old run of mocks asks for no pick")
        told = [json.loads(line) for line in (self.repo / ".ceo" / "events.jsonl").read_text().splitlines()]
        self.assertEqual(sorted((one["event"], one["slug"]) for one in told), [
            ("cut", "051-failing"), ("done", "050-merged"), ("failed", "051-failing"),
            ("merged", "050-merged"), ("started", "050-merged"), ("started", "051-failing")])
        self.assertIn("A merged order: merged into main.", [one["sentence"] for one in told])
        lines = ["repo · nothing running", "beta · 1 running · 1 held"]
        self.assertEqual([self.ceo_in(repo, "status").strip() for repo in (self.repo, beta)], lines)
        # No caller asks for the events since a time: --since is refused as any unknown flag is.
        since = self.ceo("status", "--since", told[-2]["time"])
        self.assertEqual(since.returncode, 2, since.stderr)
        self.assertIn("unrecognized arguments: --since", since.stderr)

    def test_each_record_reads_as_the_state_the_owner_sees(self):
        cases = {  # result.json, review.json, as the kernel writes them, and a vision.json from before the cut
            "070-fails": ({"state": "done"}, {"verdict": "fails", "findings": [{"counts": True}]}, {}),
            "071-review-blocked": ({"state": "done"}, {"verdict": "blocked", "reason": "no answer"}, {}),
            "072-conflict": ({"state": "done", "attention": "it conflicts with main in a.txt"}, {}, {}),
            "073-diverges": ({"state": "done", "merged": "1" * 40}, {"verdict": "survives"},
                             {"verdict": "diverges", "suggestion": "Say what it is for."}),
            "074-survives": ({"state": "done"}, {"verdict": "survives"}, {}),
            "075-blocked": ({"state": "blocked", "reason": "the worker ran past the clock."}, {}, {}),
            # Runs of spins from before spins left the kernel: one still waiting for its pick, one picked and merged.
            "076-old-spins": ({"state": "waiting", "spins": [{"spin": 1, "line": "red"}, {"spin": 2, "line": "blue"}]}, {}, {}),
            "077-old-picked": ({"state": "done", "picked": 1, "spins": [{"spin": 1}], "merged": "2" * 40},
                               {"verdict": "survives"}, {})}
        (self.repo / ".ceo" / "waiting").mkdir(parents=True)
        (self.repo / ".ceo" / "waiting" / "076-old-spins.json").write_text(json.dumps(  # as its run wrote it: no question
            {"order": "orders/076-old-spins.md", "title": "076-old-spins", "spins": cases["076-old-spins"][0]["spins"]}))
        for slug, records in cases.items():
            (self.run_dir(slug)).mkdir(parents=True)
            for name, record in zip(("result.json", "review.json", "vision.json"), records):
                if record:
                    (self.run_dir(slug) / name).write_text(json.dumps({"title": slug, **record}))
        rows = {row["slug"]: (row["state"], row["detail"])
                for row in json.loads(self.ceo_in(self.repo, "status", "--json"))["rows"]}
        self.assertEqual(rows, {
            "070-fails": ("needs attention", "a fresh reviewer found 1 problem"),
            "071-review-blocked": ("needs attention", "its review is blocked: no answer"),
            "072-conflict": ("needs attention", "it cannot be merged: it conflicts with main in a.txt"),
            "073-diverges": ("finished", "merged into main"),
            "074-survives": ("queued", "reviewed; it is merged next"),
            "075-blocked": ("needs attention", "the worker ran past the clock"),
            "076-old-spins": ("needs attention", "spins left the kernel, so its pick is taken no more: cut it"),
            "077-old-picked": ("finished", "merged into main")})
        self.assertEqual(self.ceo_in(self.repo, "status").strip(), "repo · 1 queued · 5 held")
        done = self.ceo("answer", "076-old-spins", "1")  # nothing asks for its pick
        self.assertEqual(done.returncode, 2, done.stdout)
        self.assertRegex(done.stderr, r"^ceo: refused: [^\n]+\.\n$")
        self.assertFalse((self.repo / ".ceo" / "answers").exists())

    def test_a_reviewed_round_whose_work_went_on_is_not_merged_next(self):
        for slug, headers in (("090-first", "ORDER: 090\nROUND: 1\n"),
                              ("090-round-2", "ORDER: 090\nROUND: 2\nREPLACES: orders/090-first.md\n"),
                              ("091-alone", "ORDER: 091\nROUND: 1\n")):
            (self.repo / "orders" / f"{slug}.md").write_text(f"# {slug}\n\n{headers}" + order_text("test -f built", title="")[1:])
            self.run_dir(slug).mkdir(parents=True)
            (self.run_dir(slug) / "result.json").write_text(json.dumps({"order": f"orders/{slug}.md", "title": slug, "state": "done"}))
            (self.run_dir(slug) / "review.json").write_text(json.dumps({"verdict": "survives"}))
        self.commit_all("three reviewed orders")
        rows = {row["slug"]: (row["state"], row["detail"])
                for row in json.loads(self.ceo_in(self.repo, "status", "--json"))["rows"]}
        self.assertEqual(rows, {"090-first": ("finished", "its work went on as orders/090-round-2.md"),
                                "090-round-2": ("queued", "reviewed; it is merged next"),
                                "091-alone": ("queued", "reviewed; it is merged next")})
        self.assertEqual(self.ceo_in(self.repo, "status").strip(), "repo · 2 queued")

    def test_a_round_the_door_still_merges_is_queued_though_a_later_round_is_cut(self):
        def order(slug, number, turn, after="", cut=False, verdict=None, **ran):
            (self.repo / "orders" / f"{slug}.md").write_text(
                f"# {slug}\n\nORDER: {number}\nROUND: {turn}\n" + (f"REPLACES: orders/{after}.md\n" if after else "")
                + order_text("test -f built", title="")[1:])
            if cut:
                (self.repo / "orders" / f"{slug}.cut").write_text("cut\n")
            if ran:
                (run := self.run_dir(slug)).mkdir(parents=True)
                (run / "result.json").write_text(json.dumps({"order": f"orders/{slug}.md", "head": "a" * 40, **ran}))
            if verdict:
                (run / "review.json").write_text(json.dumps({"verdict": verdict, "commit": "a" * 40}))
        # Its third round cut, the door goes back to the first.
        order("092-first", "092", 1, state="done", verdict="survives")
        order("092-round-2", "092", 2, "092-first", state="failed")
        order("092-round-3", "092", 3, "092-round-2", cut=True)
        # A round after the cut one carries the work on.
        order("093-first", "093", 1, state="done", verdict="survives")
        order("093-round-2", "093", 2, "093-first", cut=True)
        order("093-round-3", "093", 3, "093-round-2")
        # Never reviewed, so the cut ended it.
        order("094-first", "094", 1, state="done")
        order("094-round-2", "094", 2, "094-first", cut=True)
        self.commit_all("rounds")
        said = {"092-first": ("queued", "reviewed; it is merged next"),
                "092-round-2": ("finished", "its work went on as orders/092-round-3.md"),
                "093-first": ("finished", "its work went on as orders/093-round-3.md"),
                "094-first": ("finished", "its work went on as orders/094-round-2.md")}
        status, board = (json.loads(self.ceo_in(self.repo, *args)) for args in (("status", "--json"), ("board", "--name", "repo")))
        self.assertEqual({row["slug"]: (row["state"], row["detail"]) for row in status["rows"]}, said)
        self.assertEqual(board["status"]["rows"], status["rows"])
        self.assertEqual({slug for slug in said if order_active(self.repo, slug, for_merge=True)}, {"092-first"}, "the door")

    def test_written_wrong_order_says_when_the_kernel_will_file_its_next_round(self):
        wrong = "its order is written wrong: its worker says its done-when cannot pass: the proof contradicts the goal"
        base, head = "a" * 40, "b" * 40
        cases = {
            "080-built": ("ORDER: 080\nROUND: 1\n", dict(state="failed", reason=wrong, head=head), dict(base=base)),
            "081-unbuilt-cap": ("ORDER: 081\nROUND: 3\n", dict(state="failed", reason=wrong, head=base), dict(base=base)),
            "082-built-cap": ("ORDER: 082\nROUND: 3\n", dict(state="failed", reason=wrong, head=head), dict(base=base)),
            "083-bug-1-reproduce": ("ORDER: 083\nROUND: 1\n", dict(state="failed", reason=wrong, head=head), dict(base=base)),
            "084-ceo-waiting": ("ORDER: 084\nROUND: 1\n", dict(state="failed", reason=wrong, head=head), dict(base=base)),
            "085-applied": ("ORDER: 085\nROUND: 1\n", dict(state="failed", reason=wrong, head=head), dict(base=base)),
            "086-ordinary": ("ORDER: 086\nROUND: 1\n", dict(state="failed", reason="its test does not pass", head=head), dict(base=base)),
        }
        for slug, (headers, result, lock) in cases.items():
            (self.repo / "orders" / f"{slug}.md").write_text(f"# {slug}\n\n{headers}" + order_text("test -f built", title="")[1:])
            self.run_dir(slug).mkdir(parents=True)
            (self.run_dir(slug) / "result.json").write_text(json.dumps({"order": f"orders/{slug}.md", "title": slug, **result}))
            (self.repo / ".ceo" / "locks").mkdir(parents=True, exist_ok=True)
            (self.repo / ".ceo" / "locks" / f"{slug}.json").write_text(json.dumps({"order": f"orders/{slug}.md", **lock}))
        self.commit_all("written-wrong fixtures")
        (self.repo / ".ceo" / "waiting").mkdir(exist_ok=True)
        (self.repo / ".ceo" / "waiting" / "084-ceo-waiting.json").write_text(json.dumps({
            "order": "orders/084-ceo-waiting.md", "title": "084-ceo-waiting", "decision": "d1", "asks_owner": False,
            "question": "How should this stop proceed: CEO exited 1?", "detail": "CEO exited 1",
            "choices": [{"pick": "cut", "text": "cut"}]}))
        applied = self.repo / ".ceo" / "decisions" / "done-round"
        applied.mkdir(parents=True)
        (applied / "stall.json").write_text(json.dumps({"slug": "085-applied"}))
        (applied / "applied.json").write_text(json.dumps({"decision": "round"}))

        def read_both():
            st = {r["slug"]: (r["state"], r["detail"]) for r in json.loads(self.ceo_in(self.repo, "status", "--json"))["rows"]}
            bd = {r["slug"]: (r["state"], r["detail"]) for r in json.loads(self.ceo_in(self.repo, "board", "--name", "repo"))["status"]["rows"]}
            return st, bd

        owned = ("queued", f"the kernel will file the next round; {wrong}")
        expected = {
            "080-built": owned, "081-unbuilt-cap": owned, "082-built-cap": ("needs attention", wrong),
            "083-bug-1-reproduce": ("needs attention", wrong), "084-ceo-waiting": ("needs attention", wrong),
            "085-applied": ("needs attention", wrong), "086-ordinary": ("needs attention", "its test does not pass"),
        }
        st, bd = read_both()
        self.assertEqual(st, expected)
        self.assertEqual(bd, expected)

        # An uncommitted replacement round leaves board() reading main, then committing it clears round ownership on both.
        (self.repo / "orders" / "080-round-2.md").write_text(
            "# 080 round 2\n\nORDER: 080\nROUND: 2\nREPLACES: orders/080-built.md\n" + order_text("test -f built", title="")[1:])
        st, bd = read_both()
        replaced = ("finished", "its work went on as orders/080-round-2.md")
        self.assertEqual((st["080-built"], bd["080-built"]), (replaced, owned))
        self.commit_all("round 2 filed")
        st, bd = read_both()
        self.assertEqual((st["080-built"], bd["080-built"]), (replaced, replaced))

        # With ceo = "", the kernel decides nothing, so 081-unbuilt-cap is no longer owned by the kernel.
        (self.repo / "ceo.toml").write_text((self.repo / "ceo.toml").read_text() + 'ceo = ""\n')
        st, bd = read_both()
        self.assertEqual((st["081-unbuilt-cap"], bd["081-unbuilt-cap"]), (("needs attention", wrong), ("needs attention", wrong)))


class Edges(DeskCase):
    """The shared files as a hand or a full disk can leave them (order 5, round 2)."""

    def test_the_next_repository_gets_a_line_of_its_own_after_a_last_line_with_no_newline(self):
        beta = self.beta()
        self.home.mkdir(parents=True, exist_ok=True)
        (self.home / "projects.txt").write_text(str(beta))  # a hand edit left off the last newline
        self.ceo_in(self.repo, "tick")
        self.assertEqual((self.home / "projects.txt").read_text(), f"{beta}\n{self.repo}\n")

    def test_a_cut_line_of_events_is_skipped_and_counted_once_and_the_rest_is_read(self):
        def line(hour, slug, said):
            return json.dumps({"time": f"2020-01-01T{hour}:00:00.000001+00:00", "event": "done",
                               "slug": slug, "sentence": said}, ensure_ascii=False).encode()
        cut = line("09", "080-cut", "Заказ: built.")
        cut = cut[:cut.index("З".encode()) + 1]  # a write cut short by a full disk, inside a character
        (self.repo / ".ceo").mkdir(exist_ok=True)
        (self.repo / ".ceo" / "events.jsonl").write_bytes(b"\n".join([
            line("08", "079-before", "Before: built."),
            cut + line("09", "081-glued", "Glued: built."),  # the next write lands on the same line
            line("10", "082-after", "After: built.")[:40],  # cut short between characters: no JSON
            line("11", "083-last", "Last: built."), b""]))
        self.assertEqual(self.ceo_in(self.repo, "status").strip(),
                         "repo · nothing running · 2 unreadable lines in .ceo/events.jsonl")
        (self.repo / "orders" / "084-gone.cut").touch()  # the tick reads the events to tell a cut once
        self.ceo_in(self.repo, "tick")
        self.ceo_in(self.repo, "tick")
        after = (self.repo / ".ceo" / "events.jsonl").read_bytes().splitlines()[4:]
        self.assertEqual([(json.loads(told)["event"], json.loads(told)["slug"]) for told in after],
                         [("cut", "084-gone")])

    def test_a_partial_event_write_rolls_back_and_a_truncated_tail_keeps_the_next_event_readable(self):
        path = self.repo / ".ceo" / "events.jsonl"
        path.parent.mkdir(exist_ok=True)
        stamp = ceo_base.now("microseconds")
        child = (
            "import resource, signal, sys; from pathlib import Path; "
            "sys.path.insert(0, sys.argv[1]); import ceo_base; "
            "signal.signal(signal.SIGXFSZ, signal.SIG_IGN); "
            "soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE); "
            "resource.setrlimit(resource.RLIMIT_FSIZE, (int(sys.argv[3]), hard)); "
            "ceo_base.event(Path(sys.argv[2]), 'started', '901-cut', 'A worker started.', at=sys.argv[4])"
        )
        run_limited = lambda limit: subprocess.run(
            [sys.executable, "-I", "-B", "-c", child, str(CEO.parent), str(self.repo), str(limit), stamp],
            capture_output=True, text=True, timeout=30)

        # Partial write on an empty log rolls back to 0 bytes; the next merge stays readable.
        done = run_limited(80)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("ceo: the event was not written:", done.stderr)
        self.assertEqual(path.read_bytes(), b"")
        ceo_base.event(self.repo, "merged", "902-merged", "Merged.", at=stamp)
        first = path.read_bytes()
        rows, bad = ceo_base.events(self.repo)
        self.assertEqual(([(r["event"], r["slug"]) for r in rows], bad), ([("merged", "902-merged")], 0))

        # Partial write past an existing line, below its size, and missing only its trailing newline all preserve it.
        sample = json.dumps({"time": stamp, "event": "started", "slug": "901-cut",
                             "sentence": "A worker started."}, ensure_ascii=False).encode()
        for limit in (len(first) + 40, 40, len(first) + len(sample)):
            done = run_limited(limit)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("ceo: the event was not written:", done.stderr)
            self.assertEqual(path.read_bytes(), first, f"limit={limit}")

        # When rollback cannot run (ftruncate error) or a prior crash left a partial UTF-8/CR tail, the next
        # event still begins on its own line; a failed write that only fits the separator newline restores the tail.
        for tail in (b'{"sentence": "\xd0', b'{"sentence": "bare-cr\r'):
            path.write_bytes(tail)
            done = run_limited(len(tail) + 1)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(path.read_bytes(), tail)
            ceo_base.event(self.repo, "merged", "903-after-tail", "Merged after tail.", at=stamp)
            rows, bad = ceo_base.events(self.repo)
            self.assertEqual(([(r["event"], r["slug"]) for r in rows], bad), ([("merged", "903-after-tail")], 1))
        path.write_bytes(b'{"event": "started", "slug": "900-no-nl"}')
        ceo_base.event(self.repo, "merged", "903-after-json", "Merged after json.", at=stamp)
        rows, bad = ceo_base.events(self.repo)
        self.assertEqual(([(r["event"], r["slug"]) for r in rows], bad),
                         ([("started", "900-no-nl"), ("merged", "903-after-json")], 0))

        # Short write with failing ftruncate leaves partial bytes, and the next write still gets its own line.
        path.unlink()
        real_write, calls = os.write, 0
        def fail_second(fd, buf):
            nonlocal calls
            calls += 1
            if calls == 1:
                return real_write(fd, bytes(buf)[:30])
            raise OSError(errno.EFBIG, "File too large")
        err = io.StringIO()
        with patch.object(ceo_base.os, "write", side_effect=fail_second), \
             patch.object(ceo_base.os, "ftruncate", side_effect=OSError(errno.EPERM, "append-only")), \
             contextlib.redirect_stderr(err):
            ceo_base.event(self.repo, "started", "904-no-trunc", "Blocked.", at=stamp)
        self.assertIn("File too large", err.getvalue())
        self.assertEqual(len(path.read_bytes()), 30)
        ceo_base.event(self.repo, "merged", "905-recovered", "Recovered.", at=stamp)
        rows, bad = ceo_base.events(self.repo)
        self.assertEqual(([(r["event"], r["slug"]) for r in rows], bad), ([("merged", "905-recovered")], 1))

        # A two-step short write completes intact; a zero-byte write or Stopped mid-write rolls back cleanly.
        path.write_bytes(b"")
        step_calls = 0
        def split_write(fd, buf):
            nonlocal step_calls
            step_calls += 1
            raw = bytes(buf)
            return real_write(fd, raw[:25] if step_calls == 1 else raw)
        with patch.object(ceo_base.os, "write", side_effect=split_write):
            ceo_base.event(self.repo, "done", "906-split", "Split.", at=stamp)
        saved = path.read_bytes()
        self.assertEqual([(r["event"], r["slug"]) for r in ceo_base.events(self.repo)[0]], [("done", "906-split")])

        for second, expected in ((lambda: 0, None), (lambda: (_ for _ in ()).throw(ceo_base.Stopped("SIGTERM")), ceo_base.Stopped)):
            n = 0
            def partial(fd, buf):
                nonlocal n
                n += 1
                return real_write(fd, bytes(buf)[:20]) if n == 1 else second()
            with patch.object(ceo_base.os, "write", side_effect=partial), contextlib.redirect_stderr(io.StringIO()) as out:
                if expected:
                    with self.assertRaises(expected):
                        ceo_base.event(self.repo, "started", "907-stop", "Stopped.", at=stamp)
                else:
                    ceo_base.event(self.repo, "started", "907-zero", "Zero.", at=stamp)
                    self.assertIn("short write", out.getvalue())
            self.assertEqual(path.read_bytes(), saved)

        # Default SIGXFSZ termination leaves a partial tail; the next merge still lands on its own line.
        path.unlink()
        killed = subprocess.run(
            [sys.executable, "-I", "-B", "-c",
             "import resource, signal, sys; from pathlib import Path; "
             "sys.path.insert(0, sys.argv[1]); import ceo_base; "
             "signal.signal(signal.SIGXFSZ, signal.SIG_DFL); "
             "soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE); "
             "resource.setrlimit(resource.RLIMIT_FSIZE, (80, hard)); "
             "ceo_base.event(Path(sys.argv[2]), 'started', '908-sigxfsz', 'Killed.', at=sys.argv[3])",
             str(CEO.parent), str(self.repo), stamp],
            capture_output=True, text=True, timeout=30)
        self.assertEqual(killed.returncode, -signal.SIGXFSZ)
        self.assertEqual(len(path.read_bytes()), 80)
        ceo_base.event(self.repo, "merged", "909-after-sigxfsz", "After signal.", at=stamp)
        rows, bad = ceo_base.events(self.repo)
        self.assertEqual(([(r["event"], r["slug"]) for r in rows], bad), ([("merged", "909-after-sigxfsz")], 1))


class Memory(DeskCase):
    """Each memory file over what a session loads, a red line of its own under the status line (order 231)."""

    def notebook(self, config, folder=None):
        """The index of the Claude Code notebook kept for folder, this one by default, under the Claude Code folder
        config."""
        return config / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(folder or self.repo)) / "memory" / "MEMORY.md"

    def on_terminal(self):
        """What status prints to a terminal of its own."""
        main, child = pty.openpty()
        proc = subprocess.Popen([sys.executable, str(CEO), "status"], cwd=self.repo, env=self.env, stdout=child,
                                stderr=subprocess.DEVNULL)
        os.close(child)
        seen = b""
        with contextlib.suppress(OSError):  # read until its last writer has left
            while chunk := os.read(main, 4096):
                seen += chunk
        os.close(main)
        self.assertEqual(proc.wait(timeout=120), 0)
        return seen.decode().splitlines()

    def test_each_file_over_200_lines_or_25000_bytes_is_a_line_of_its_own_red_on_a_terminal(self):
        config = Path(self.env["CLAUDE_CONFIG_DIR"])  # a scratch folder, as TickCase sets it
        lessons, notebook = self.repo / "LESSONS.md", self.notebook(config)

        def memory():
            return json.loads(self.ceo_in(self.repo, "status", "--json"))["memory"]
        self.assertEqual((self.ceo_in(self.repo, "status"), memory()), ("repo · nothing running\n", []))  # none
        notebook.parent.mkdir(parents=True)
        lessons.write_text("- a lesson\n" * 200)
        notebook.write_bytes((b"x" * 124 + b"\n") * 200)  # 200 lines and 25,000 bytes load whole
        self.assertEqual((self.ceo_in(self.repo, "status"), memory()), ("repo · nothing running\n", []))
        lessons.write_text("- a lesson\n" * 201)
        notebook.write_bytes(b"x" * 25001)  # one line, with no newline
        written = {path: path.read_bytes() for path in config.rglob("*") if path.is_file()}
        self.assertEqual(memory(), [{"file": str(lessons), "lines": 201, "bytes": 2211},
                                    {"file": str(notebook), "lines": 1, "bytes": 25001}])
        said = [f"LESSONS.md is 201 lines and 2,211 bytes, over the 200 lines or 25,000 bytes a session loads: only "
                f"its top loads ({lessons})", f"MEMORY.md is 1 line and 25,001 bytes, over the 200 lines or 25,000 "
                f"bytes a session loads: only its top loads ({notebook})"]
        self.assertEqual(self.ceo_in(self.repo, "status").splitlines(), ["repo · nothing running", *said])
        self.assertEqual(self.on_terminal(), ["repo · nothing running", *(f"\033[31m{one}\033[0m" for one in said)])
        self.assertEqual({path: path.read_bytes() for path in config.rglob("*") if path.is_file()}, written)
        # A worktree shares its main folder's notebook; with CLAUDE_CONFIG_DIR empty, the folder is ~/.claude.
        self.git("worktree", "add", "-q", "--detach", str(self.tmp / "wt"))
        home = self.notebook(self.tmp / "home" / ".claude")
        home.parent.mkdir(parents=True)
        home.write_text("- a note\n" * 250)
        self.env.update(CLAUDE_CONFIG_DIR="", HOME=str(self.tmp / "home"))
        self.assertEqual(json.loads(self.ceo_in(self.tmp / "wt", "status", "--json"))["memory"],
                         [{"file": str(home), "lines": 250, "bytes": 2250}])  # the worktree has no LESSONS.md

    def test_the_notebook_path_is_absolute_for_a_relative_config_and_found_with_the_metadata_kept_apart(self):
        # A relative CLAUDE_CONFIG_DIR is taken from the folder status runs in, and named absolute.
        notebook = self.notebook(self.repo / "claude-config")
        notebook.parent.mkdir(parents=True)
        notebook.write_text("- a note\n" * 201)
        self.env["CLAUDE_CONFIG_DIR"] = "claude-config"
        self.assertEqual(json.loads(self.ceo_in(self.repo, "status", "--json"))["memory"],
                         [{"file": str(notebook), "lines": 201, "bytes": 1809}])
        # With its git metadata in a folder apart (--separate-git-dir), the notebook is the work tree's own.
        apart, config = self.tmp / "apart", self.tmp / "claude"
        subprocess.run(["git", "init", "-q", "-b", "main", "--separate-git-dir", str(self.tmp / "metadata"),
                        str(apart)], env=self.env, check=True, capture_output=True)
        notebook = self.notebook(config, apart)
        notebook.parent.mkdir(parents=True)
        notebook.write_text("- a note\n" * 201)
        self.env["CLAUDE_CONFIG_DIR"] = str(config)
        self.assertEqual(json.loads(self.ceo_in(apart, "status", "--json"))["memory"],
                         [{"file": str(notebook), "lines": 201, "bytes": 1809}])


if __name__ == "__main__":
    unittest.main()
