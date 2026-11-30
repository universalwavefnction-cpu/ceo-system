"""Incomplete base checks distinguish clone failures from checks that never finished."""
import errno
import json
import os
from unittest.mock import patch

import ceo
import ceo_workspace
import test_tick
from test_ceo import order_text


class DryRunFailures(test_tick.TickCase):
    def legacy_record(self, slug):
        base = self.git("rev-parse", "HEAD")
        order = f"orders/{slug}.md"
        dry = {"base": base, "exit_code": None,
               "output": f"no copy of commit {base} could be made: no-copy"}
        lock = self.repo / ".ceo" / "locks" / f"{slug}.json"
        lock.parent.mkdir(parents=True)
        lock.write_text(json.dumps({"order": order, "base": base, "cleared": True,
                                   "done_when": ceo.parse_order((self.repo / order).read_text())[1],
                                   "dry_run": dry}))
        return lock

    def test_a_legacy_copy_failure_is_checked_again_before_starting_the_worker(self):
        slug = "901-legacy-copy"
        self.commit_order(f"{slug}.md")
        lock = self.legacy_record(slug)
        done = self.ceo("run", f"orders/{slug}.md", "--worker", self.model("build"))
        self.assertEqual(done.returncode, 0, done.stderr)
        result = self.read(slug)
        self.assertEqual((result["state"], result["worker_exit"]), ("done", 0))
        self.assertEqual(result["dry_run"]["exit_code"], 1)
        self.assertEqual(result["dry_run"], json.loads(lock.read_text())["dry_run"])
        self.assertFalse((self.repo / ".ceo" / f"{slug}.dry-run").exists())

    def test_legacy_copy_failure_text_cannot_admit_a_timed_out_check(self):
        slug = "902-legacy-timeout"
        marker = self.tmp / "worker-ran"
        self.stub.write_text(f"from pathlib import Path\nPath({str(marker)!r}).touch()\n" + self.stub.read_text())
        self.commit_order(f"{slug}.md", order_text("echo dry-clock; sleep 30; exit 1"))
        lock = self.legacy_record(slug)
        done = self.ceo("run", f"orders/{slug}.md", "--worker", self.model("build"),
                        "--timeout", "1")
        self.assertEqual(done.returncode, 2, done.stderr)
        result = self.read(slug)
        self.assertEqual((result["state"], result["worker_exit"]), ("blocked", None))
        self.assertEqual(result["dry_run"]["output"], "dry-clock")
        self.assertIsNone(result["dry_run"]["exit_code"])
        self.assertFalse(marker.exists())
        self.assertNotIn("worker", json.loads(lock.read_text()))
        self.assertEqual(result["survivors"], [])
        self.assertFalse((self.repo / ".ceo" / f"{slug}.dry-run").exists())

    def test_an_os_error_starting_the_clone_still_starts_the_worker(self):
        slug = "903-copy-error"
        self.commit_order(f"{slug}.md")
        git, attempted = ceo_workspace.git, []

        def clone_error(*args, **kwargs):
            if args[0] == "clone":
                attempted.append(True)
                raise BlockingIOError(errno.EAGAIN, "could not spawn git clone")
            return git(*args, **kwargs)

        with patch.dict(os.environ, self.env, clear=True), patch.object(ceo_workspace, "git", clone_error):
            code = ceo.main(["run", str(self.repo / "orders" / f"{slug}.md"),
                             "--worker", self.model("build")])
        result = self.read(slug)
        self.assertEqual(len(attempted), 1)
        self.assertEqual((code, result["state"], result["worker_exit"]), (0, "done", 0))
        self.assertTrue(result["dry_run"]["copy_failed"])
        self.assertIsNone(result["dry_run"]["exit_code"])
        self.assertIn("could not spawn git clone", result["dry_run"]["output"])
        self.assertFalse((self.repo / ".ceo" / f"{slug}.dry-run").exists())

    def test_an_os_error_starting_the_check_does_not_start_the_worker(self):
        slug = "904-check-error"
        marker = self.tmp / "worker-ran"
        self.stub.write_text(f"from pathlib import Path\nPath({str(marker)!r}).touch()\n" + self.stub.read_text())
        self.commit_order(f"{slug}.md")
        with patch.dict(os.environ, self.env, clear=True), patch.object(
                ceo_workspace, "run_bounded", side_effect=OSError(errno.EAGAIN, "could not spawn bash")):
            code = ceo.main(["run", str(self.repo / "orders" / f"{slug}.md"),
                             "--worker", self.model("build")])
        result = self.read(slug)
        self.assertEqual((code, result["state"], result["worker_exit"]), (2, "blocked", None))
        self.assertFalse(marker.exists())
        self.assertFalse(result["dry_run"].get("copy_failed"))
        self.assertIn("could not spawn bash", result["dry_run"]["output"])
        self.assertFalse((self.repo / ".ceo" / f"{slug}.dry-run").exists())
