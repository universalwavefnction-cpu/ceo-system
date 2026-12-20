"""The status's running count, end to end: an order counts as running while a live process works on it, the
door's gate included, and only then; one that waits for a tick, as for the kernel to file its next round, is queued."""
import fcntl
import json
import os
import shlex
import sys
import unittest

from test_ceo import order_text
from test_desk import DeskCase


class Running(DeskCase):
    def states(self):
        """{slug: (state, detail)} of status --json, the board's status rows, and the status line."""
        status = {r["slug"]: (r["state"], r["detail"]) for r in json.loads(self.ceo_in(self.repo, "status", "--json"))["rows"]}
        board = {r["slug"]: (r["state"], r["detail"]) for r in json.loads(self.ceo_in(self.repo, "board", "--name", "repo"))["status"]["rows"]}
        self.assertEqual(status, board)
        return status, self.ceo_in(self.repo, "status").splitlines()[0]

    def test_the_door_gating_one_of_two_approved_orders_counts_that_one_running_and_the_other_queued(self):
        first, second = "094-merge", "095-next"
        for slug in (first, second):  # both write shared.txt: the second cannot join the first's check, and waits
            self.assertEqual(self.reviewed(slug, worker="same", done_when="test -f shared.txt")["state"], "done")
            self.assertEqual(self.read(slug, "review.json")["verdict"], "survives")
        gating, release = self.tmp / "gating", self.tmp / "gate-release"
        self.gate(f'touch "{gating}"\nwhile [ ! -e "{release}" ]; do sleep 0.05; done')
        door = self.ceo_bg("door")
        try:
            self.wait_for(gating.exists, "the door is running the gate")
            live = [(a["slug"], a["role"]) for a in json.loads(self.ceo_in(self.repo, "status", "--json"))["agents"]]
            self.assertEqual(live, [(first, "door")])
            rows, summary = self.states()
        finally:
            release.touch()
            _, errors = door.communicate(timeout=60)
        self.assertEqual(door.returncode, 0, errors)
        self.assertEqual((rows[first], rows[second]), (("in progress", "it is being merged"),
                                                       ("queued", "reviewed; it is merged next")))
        self.assertEqual(summary, "repo · 1 running · 1 queued")

    def test_the_door_checking_three_orders_in_one_gate_counts_all_three_running(self):
        pieces = ("094-merge", "095-rider", "096-rider")
        for slug in pieces:
            self.assertEqual(self.reviewed(slug)["state"], "done")
        gating, release = self.tmp / "gating", self.tmp / "gate-release"
        self.gate("set -e\n" + "".join(f"test -f {slug}.txt\n" for slug in pieces)
                  + f'touch "{gating}"\nwhile [ ! -e "{release}" ]; do sleep 0.05; done')
        door = self.ceo_bg("door")
        try:
            self.wait_for(gating.exists, "the gate sees all three orders in its checkout")
            live = json.loads(self.ceo_in(self.repo, "status", "--json"))["agents"]
            rows, summary = self.states()
        finally:
            release.touch()
            _, errors = door.communicate(timeout=60)
        self.assertEqual(door.returncode, 0, errors)
        self.assertEqual(sorted((a["slug"], a["role"], a["phase"]) for a in live), [(slug, "door", "gate") for slug in pieces])
        self.assertEqual({slug: rows[slug] for slug in pieces}, dict.fromkeys(pieces, ("in progress", "it is being merged")))
        self.assertEqual(summary, "repo · 3 running")
        for slug in pieces:
            self.assertTrue(self.read(slug).get("merged"), f"{slug} did not land")

    def test_an_order_awaiting_its_kernel_round_is_queued_while_another_orders_worker_runs(self):
        waits, builds = "081-unpassable", "082-building"
        worker = shlex.join([sys.executable, "-c", "import sys\nsys.stdin.read()\nprint('Cannot pass: the proof contradicts itself')"])
        self.commit_order(f"{waits}.md", order_text("test -f built && test ! -f built"))
        run = self.ceo("run", f"orders/{waits}.md", "--worker", worker)
        self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
        # Another order's worker at work: its signed run lock held by a live process, as run() holds it.
        locks = self.repo / ".ceo" / "locks"
        self.run_dir(builds).mkdir(parents=True)
        (locks / f"{builds}.json").write_text(json.dumps({"order": f"orders/{builds}.md", "title": builds, "groups": []}))
        with open(locks / f"{builds}.run", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            lock.write(f"{os.getpid()}\n")
            lock.flush()
            agents = json.loads(self.ceo_in(self.repo, "status", "--json"))["agents"]
            self.assertEqual([(a["slug"], a["role"]) for a in agents], [(builds, "worker")])
            rows, summary = self.states()
        self.assertEqual(rows[builds], ("in progress", "a worker is building it"))
        self.assertEqual(rows[waits][0], "queued")
        self.assertTrue(rows[waits][1].startswith("the kernel will file the next round"), rows[waits])
        self.assertEqual(summary, "repo · 1 running · 1 queued")


if __name__ == "__main__":
    unittest.main()
