"""The bell: ring() records once in .ceo/bells what the owner should hear, sends nothing, and his status file carries it."""
import json
import os
import socket
import subprocess
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import ceo
import ceo_status
from test_ceo import order_text
from test_filed import hold_ceo, stall_clock
from test_tick import TickCase

T = datetime(2026, 10, 26, 9, 0, tzinfo=timezone.utc).timestamp()  # a stop after BELL_SINCE
HOUR = 3600


class BellCase(TickCase):
    def setUp(self):
        super().setUp()
        (self.repo / ".ceo").mkdir()
        self.bells = self.repo / ".ceo" / "bells"

    def commit(self, message, at=None):
        env = {**self.env, **({"GIT_AUTHOR_DATE": at, "GIT_COMMITTER_DATE": at} if at else {})}
        for args in (["add", "-A"], ["commit", "-qm", message]):
            subprocess.run(["git", *args], cwd=self.repo, env=env, check=True, capture_output=True)
        return self.git("rev-parse", "HEAD")

    def order(self, slug, ready=True, header=""):
        """An order filed in orders/; ready, with the readiness record of a pass that found it eligible at T."""
        (self.repo / "orders" / f"{slug}.md").write_text(f"# {slug}\n{header}" + order_text("false", title=""))
        if ready:
            self.record(slug, since=datetime.fromtimestamp(T, timezone.utc).isoformat(), reason="")

    def record(self, slug, **found):
        (self.repo / ".ceo" / "ready").mkdir(exist_ok=True)
        (self.repo / ".ceo" / "ready" / f"{slug}.json").write_text(json.dumps(found))

    def stop(self, slug, state, at, record="result.json", **more):
        path = self.repo / ".ceo" / "runs" / slug / record
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"order": f"orders/{slug}.md", "title": slug,
                                    "verdict" if record == "review.json" else "state": state, **more}))
        os.utime(path, (at, at))

    def started(self, at):
        with open(self.repo / ".ceo" / "events.jsonl", "a") as out:
            out.write(json.dumps({"time": datetime.fromtimestamp(at, timezone.utc).isoformat(), "event": "started",
                                  "slug": "000-x", "sentence": "s."}) + "\n")

    def watch(self, at, minutes=45):
        """The tick's stall watch at the clock at: each stop recorded once, or released by progress."""
        ceo.record_stalls(self.repo, ceo.stall_snapshot(self.repo, ceo.ready_times(self.repo)), at, minutes)

    def ring(self, at):
        """Ring once at the clock at; every bell rung so far, by key."""
        ceo.ring(self.repo, ceo.stall_snapshot(self.repo, ceo.ready_times(self.repo)), at)
        return {one["key"]: one for one in (json.loads(path.read_text()) for path in self.bells.glob("*.json"))}

    def plan(self, name, *orders):
        (self.repo / "plans").mkdir(exist_ok=True)
        (self.repo / "plans" / f"{name}.md").write_text(f"# The {name} plan\n"
                                                        + "".join(f"- orders/{one}.md — It.\n" for one in orders))


class Attention(BellCase):
    def test_a_stopped_ready_order_rings_after_30_minutes_and_once(self):
        self.order("003-failed")
        self.commit("orders")
        self.stop("003-failed", "failed", T)
        self.assertEqual(self.ring(T + 29 * 60), {})
        self.assertEqual(self.ring(T + 30 * 60), {}, "30 minutes is not over 30")
        found = self.ring(T + 31 * 60)
        key = f"attention 003-failed {int(T)}"
        self.assertEqual(list(found), [key])
        self.assertEqual({name: found[key][name] for name in ("key", "kind", "line")},
                         dict(key=key, kind="attention",
                              line="`003-failed` is held since 2026-10-26T09:00+00:00: failed"))
        self.assertLess(abs(datetime.fromisoformat(found[key]["time"]) - datetime.now(timezone.utc)),
                        timedelta(minutes=5))
        path = self.bells / f"attention-003-failed-{int(T)}.json"
        written = path.read_bytes()
        self.assertEqual(self.ring(T + 5 * HOUR), found)
        self.assertEqual(path.read_bytes(), written, "a bell was written twice")
        self.stop("003-failed", "failed", T + 6 * HOUR)  # a new stop is a new key: it rings once more
        self.assertEqual(len(self.ring(T + 7 * HOUR)), 2)

    def test_each_stop_state_rings_and_no_other(self):
        for slug in ("001-a", "002-b", "003-c", "004-d", "005-e", "006-f", "007-g"):
            self.order(slug)
        self.commit("orders")
        self.stop("001-a", "failed", T)
        self.stop("002-b", "fails", T, "review.json")
        self.stop("003-c", "blocked", T, "review.json")
        self.stop("004-d", "diverges", T)
        self.stop("005-e", "done", T)
        self.stop("006-f", "survives", T, "review.json")
        self.stop("007-g", "retry", T)
        self.assertEqual(sorted(one["line"].split()[0] for one in self.ring(T + HOUR).values()),
                         ["`001-a`", "`002-b`", "`003-c`", "`004-d`"])

    def test_no_bell_for_an_order_never_eligible_waiting_cut_merged_or_inactive(self):
        self.order("001-draft", ready=False)
        for slug in ("002-waits", "003-cut", "004-merged", "005-old"):
            self.order(slug)
        self.order("005-round-2", header="ROUND: 2\nREPLACES: orders/005-old.md\n")
        (self.repo / "orders" / "003-cut.cut").write_text("no\n")
        self.commit("orders")
        for slug in ("001-draft", "002-waits", "003-cut", "005-old"):
            self.stop(slug, "failed", T)
        self.stop("004-merged", "failed", T, merged="1" * 40)
        (self.repo / ".ceo" / "waiting").mkdir()
        (self.repo / ".ceo" / "waiting" / "002-waits.json").write_text(json.dumps({"order": "orders/002-waits.md"}))
        self.assertEqual(self.ring(T + HOUR), {})

    def test_no_stop_before_BELL_SINCE_rings_and_the_cutoff_is_read_when_ring_runs(self):
        self.assertEqual(ceo.BELL_SINCE, datetime(2026, 10, 25, tzinfo=timezone.utc).timestamp())
        self.order("011-old")
        self.order("012-edge")
        self.commit("orders")
        self.stop("011-old", "failed", ceo.BELL_SINCE - 1)
        self.stop("012-edge", "failed", ceo.BELL_SINCE)  # at the cut-off rings
        self.assertEqual([one["line"].split()[0] for one in self.ring(T).values()], ["`012-edge`"])
        with mock.patch.object(ceo_status, "BELL_SINCE", 0):
            self.assertEqual(len(self.ring(T)), 2)


class Unstarted(BellCase):
    def stall(self, slug):
        return json.loads((self.repo / ".ceo" / "stalls" / f"{slug}.json").read_text())

    def test_an_order_not_started_rings_once_its_stall_clock_passes_and_once_for_each_stall(self):
        self.order("001-one", ready=False)
        self.commit("an order")
        since = datetime.fromtimestamp(T, timezone.utc).isoformat()
        self.record("001-one", since=since, reason="below the disk floor")
        self.watch(T + 45 * 60)
        self.assertEqual(self.ring(T + 45 * 60), {}, "it rang before its stall clock, 45 minutes, passed")
        self.watch(T + 46 * 60)
        found = self.ring(T + 46 * 60)
        key = f"unstarted 001-one {self.stall('001-one')['since']}"
        self.assertEqual({key: (one["kind"], one["line"]) for key, one in found.items()},
                         {key: ("unstarted", "`001-one` is eligible and not started: below the disk floor")})
        self.record("001-one", since=since, reason="below the RAM floor")
        self.watch(T + HOUR)
        self.assertEqual(self.ring(T + HOUR), found, "it rang twice for one stall")
        self.record("001-one", since=since, reason="")  # its run began
        self.assertEqual(self.ring(T + HOUR), found)
        # Its worker met an api error: the run's progress restarts the clock, and a refusal after it rings once more.
        self.stop("001-one", "retry", T + 2 * HOUR)
        self.record("001-one", since=since, reason="below the disk floor")
        self.watch(T + 2 * HOUR + 45 * 60)
        self.assertEqual(self.ring(T + 2 * HOUR + 45 * 60), found, "it rang before the clock from the run passed")
        self.watch(T + 2 * HOUR + 46 * 60)
        self.assertEqual(sorted(self.ring(T + 2 * HOUR + 46 * 60)),
                         sorted([key, f"unstarted 001-one {self.stall('001-one')['since']}"]))

    def test_a_record_that_cannot_be_read_rings_nothing(self):
        self.record("001-one", since="x", reason="r")
        (self.repo / ".ceo" / "ready" / "002-two.json").write_text("{")
        self.watch(T + HOUR)
        self.assertEqual(self.ring(T + HOUR), {})


class SendsNothing(BellCase):
    def test_a_ring_writes_only_its_bells_and_opens_no_socket(self):
        self.order("003-failed")
        self.order("004-refused", ready=False)
        self.commit("two orders", "2026-10-25T10:00:00Z")
        (self.repo / "IDEAS.md").write_text("# Ideas\n")
        self.commit("an idea", "2026-10-25T11:00:00Z")
        self.record("004-refused", since="2026-10-25T10:00:00+00:00", reason="below the disk floor")
        self.stop("003-failed", "failed", T)
        self.watch(T + HOUR)  # both stopped: the one refused at every start past its stall clock
        (self.repo / "STATUS.md").write_text("# Status\n")

        def files():
            return {path: path.read_bytes() for path in self.repo.rglob("*") if path.is_file() and ".git" not in
                    path.parts and path.parent != self.bells}
        before = files()
        with mock.patch.object(socket, "socket", side_effect=AssertionError("a ring opened a socket")):
            self.ring(T + HOUR)
            found = self.ring(T + HOUR)
        self.assertEqual(sorted(one["kind"] for one in found.values()), ["attention", "unstarted"])
        self.assertEqual(files(), before, "a ring wrote outside its bells")
        self.assertFalse((self.repo / ".ceo" / "waiting").exists())


class Tick(BellCase):
    def refused(self):
        """An order filed under a plan whose worker would share its reviewer's vendor: refused at every start."""
        (self.repo / "orders" / "001-one.md").write_text(order_text("false") + "\n## Worker\nsame\n")
        with open(self.repo / "ceo.toml", "a") as conf:
            conf.write('[workers]\nsame = "same-cmd"\n')
        self.plan("stuck", "001-one")

    def test_the_tick_rings_once_a_pass_and_a_bell_cannot_stop_it(self):
        self.refused()
        self.commit("a plan")
        hold_ceo(self)
        self.tick()
        self.assertFalse(any(self.bells.glob("*.json")), "a bell before its stall clock, 45 minutes, passed")
        stall_clock(self, 0)
        self.tick()
        self.assertEqual([json.loads(path.read_text())["kind"] for path in self.bells.glob("*.json")], ["unstarted"])
        self.tick()
        self.assertEqual(len(list(self.bells.glob("*.json"))), 1, "the bell rang twice")
        for path in self.bells.glob("*.json"):
            path.unlink()
        self.bells.rmdir()
        self.bells.write_text("")  # no folder can be made for the bells
        done = self.ceo("tick")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("ceo: stalls could not be read:", done.stderr)

    def test_a_failed_fetch_with_a_cached_origin_reads_the_folders_orders_as_the_tick_does(self):
        self.commit("initial main")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")  # a cached origin's main, without the order
        self.refused()
        self.commit("a plan and its order in the folder")
        self.git("remote", "add", "origin", str(self.tmp / "missing-origin.git"))  # every fetch fails
        hold_ceo(self)
        stall_clock(self, 0)  # the alarm's clock, due at once
        for _ in range(2):
            self.tick()
            self.assertIn("Orders: orders run from your folder; origin fetch failed",
                          (self.repo / "STATUS.md").read_text())
        self.assertTrue(json.loads((self.repo / ".ceo" / "ready" / "001-one.json").read_text())["reason"])
        stall = json.loads((self.repo / ".ceo" / "stalls" / "001-one.json").read_text())["since"]
        self.assertEqual([json.loads(path.read_text())["key"] for path in self.bells.glob("*.json")],
                         [f"unstarted 001-one {stall}"])


class StatusFile(BellCase):
    def test_the_status_file_carries_the_bells_of_the_last_day_newest_first(self):
        self.commit("start")
        self.bells.mkdir()
        nowish = datetime.now(timezone.utc)
        for name, ago in (("old", timedelta(days=1, minutes=1)), ("older", timedelta(days=3)),
                          ("hour", timedelta(hours=1)), ("minute", timedelta(minutes=1))):
            (self.bells / f"{name}.json").write_text(json.dumps(dict(key=f"plan {name}", kind="plan", line=name,
                                                                     time=(nowish - ago).isoformat())))
        (self.bells / "broken.json").write_text("{")
        out = self.tmp / "repo.json"
        done = self.ceo("board", "--name", "repo", "--out", str(out))
        self.assertEqual(done.returncode, 0, done.stderr)
        found = json.loads(out.read_text())
        self.assertEqual([one["line"] for one in found["bells"]], ["minute", "hour"])
        self.assertEqual(set(found["bells"][0]), {"key", "kind", "line", "time"})
        self.assertEqual(found["status"], json.loads(self.ceo("status", "--json").stdout))
        self.assertNotIn("bell", json.dumps(found["status"]), "a bell is a row of status --json")


if __name__ == "__main__":
    unittest.main()
