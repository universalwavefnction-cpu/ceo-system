"""The code line scale: config, counting, status/board reporting, and one slimming order per merge over code_limit."""
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ceo
import ceo_scale
from test_door import DoorCase


class Scale(DoorCase):
    def writer_cmd(self, name, lines_count, extra_files=()):
        """A worker stub that sets app.py to lines_count lines, writes small extra files, and commits."""
        script = self.tmp / f"worker-{name}.py"
        extra = "".join(
            f"Path({ef!r}).parent.mkdir(parents=True, exist_ok=True)\n"
            f"Path({ef!r}).write_text('z = 1\\n' * 40)\n"
            f"subprocess.run(['git', 'add', '--', {ef!r}], check=True)\n"
            for ef in extra_files
        )
        script.write_text(
            "import subprocess, sys\nfrom pathlib import Path\n"
            "sys.stdin.buffer.read()\n"
            f"Path('app.py').write_text('x = 1\\n' * {lines_count})\n"
            "subprocess.run(['git', 'add', '--', 'app.py'], check=True)\n"
            + extra
            + f"subprocess.run(['git', 'commit', '-qm', 'set app.py to {lines_count} lines'], check=True)\n"
        )
        return shlex.join([sys.executable, "-B", str(script)])

    def fail_worker(self):
        return shlex.join([sys.executable, "-B", "-c", "import sys; sys.stdin.buffer.read(); sys.exit(1)"])

    def merge_order(self, slug, lines_count, extra_files=()):
        body = (
            f"# Set app to {lines_count} lines\n\n"
            "Serves: on top\n\n"
            "## Goal\nSet app.py lines.\n\n"
            "## Done when\n```bash\n"
            f'test "$(wc -l < app.py | tr -d " ")" -eq {lines_count}\n'
            "```\n\n## Not asked\nNothing else.\n"
        )
        self.commit_order(f"{slug}.md", body)
        ran = self.ceo("run", f"orders/{slug}.md", "--worker", self.writer_cmd(slug, lines_count, extra_files))
        self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
        rev = self.ceo("review", f"orders/{slug}.md", "--reviewer", self.model("clean"))
        self.assertEqual(rev.returncode, 0, rev.stdout + rev.stderr)
        doored = self.door()
        self.assertEqual(doored.returncode, 0, doored.stdout + doored.stderr)
        self.assertTrue(self.settled(slug), self.read(slug))

    def slim_orders_on_origin(self):
        self.git("fetch", "-q", "origin", "main")
        return sorted(p for p in ceo.listed(self.repo, "origin/main", "orders").splitlines() if p.endswith("-slim-code.md"))

    def wait_run(self, slug, state=None):
        res = self.repo / ".ceo" / "runs" / slug / "result.json"
        lock = self.repo / ".ceo" / "locks" / f"{slug}.run"
        self.wait_for(
            lambda: res.exists() and (state is None or ceo.read_json(res).get("state") == state) and not ceo.held(lock),
            f"{slug} ended",
        )

    def test_config_validation_and_line_counting_exclusions(self):
        with tempfile.TemporaryDirectory() as tmp:
            probe = Path(tmp)
            self.assertEqual(ceo_scale.code_limit(probe), 6700)
            self.assertEqual(ceo_scale.code_serves(probe), "on top")
            self.assertIsNone(ceo_scale.reading(probe))

            (probe / "app.py").write_text("a = 1\n" * 15)
            (probe / "test_big.py").write_text("t = 1\n" * 500)
            (probe / "ears").mkdir()
            (probe / "ears" / "e.py").write_text("e = 1\n" * 500)
            (probe / "tools").mkdir()
            (probe / "tools" / "t.py").write_text("u = 1\n" * 500)
            (probe / "subdir.py").mkdir()
            os.symlink(probe / "test_big.py", probe / "linked.py")

            self.assertEqual(ceo_scale.count_disk(probe), (15, True))
            self.assertEqual(ceo_scale.reading(probe), {"lines": 15, "limit": 6700})

            (probe / "ceo.toml").write_text('code_limit = 20\ncode_limit_serves = "intents/keep.md #k1 part"\n')
            self.assertEqual(ceo_scale.reading(probe), {"lines": 15, "limit": 20})
            self.assertEqual(ceo_scale.code_serves(probe), "intents/keep.md #k1 part")

            (probe / "ceo.toml").write_text('code_limit_serves = "intents/keep.md on top"\n')
            self.assertEqual(ceo_scale.code_serves(probe), "intents/keep.md on top")

            for bad in ("code_limit = 0\n", "code_limit = -5\n", "code_limit = true\n", 'code_limit = "6600"\n', "code_limit = 1.5\n"):
                (probe / "ceo.toml").write_text(bad)
                with self.assertRaises(ceo.Refused, msg=bad):
                    ceo_scale.code_limit(probe)

            for bad_serves in (
                'code_limit_serves = "intents/keep.md #k1"\n',
                'code_limit_serves = "intents/keep.md #k1 finishes"\n',
                'code_limit_serves = "not valid"\n',
                "code_limit_serves = 123\n",
            ):
                (probe / "ceo.toml").write_text(bad_serves)
                with self.assertRaises(ceo.Refused, msg=bad_serves):
                    ceo_scale.code_serves(probe)

        # Tree counting also excludes test_*.py, subfolders, and symlinks.
        (self.repo / "app.py").write_text("a = 1\n" * 12)
        (self.repo / "test_extra.py").write_text("t = 1\n" * 80)
        (self.repo / "ears").mkdir()
        (self.repo / "ears" / "e.py").write_text("e = 1\n" * 80)
        (self.repo / "tools").mkdir()
        (self.repo / "tools" / "t.py").write_text("u = 1\n" * 80)
        os.symlink("test_extra.py", self.repo / "linked.py")
        self.commit_all("seed tree counting")
        self.assertEqual(ceo_scale.count_tree(self.repo, "HEAD"), (12, True))

    def test_status_and_board_report_count_and_limit_or_omit_when_unused(self):
        plain = self.ceo("status")
        self.assertEqual(plain.returncode, 0, plain.stderr)
        self.assertEqual(plain.stdout.strip(), "repo · nothing running")
        st_json = json.loads(self.ceo("status", "--json").stdout)
        self.assertNotIn("code", st_json)
        bd_json = json.loads(self.ceo("board", "--name", "repo").stdout)
        self.assertEqual(bd_json["status"], st_json)

        (self.repo / "app.py").write_text("x = 1\n" * 25)
        self.commit_all("add top-level python")
        self.assertIn("code 25 / 6,700 lines", self.ceo("status").stdout)
        st_def = json.loads(self.ceo("status", "--json").stdout)
        self.assertEqual(st_def["code"], {"lines": 25, "limit": 6700})
        self.assertEqual(json.loads(self.ceo("board", "--name", "repo").stdout)["status"], st_def)

        (self.repo / "ceo.toml").write_text((self.repo / "ceo.toml").read_text() + "code_limit = 20\n")
        self.assertIn("code 25 / 20 lines", self.ceo("status").stdout)
        st_custom = json.loads(self.ceo("status", "--json").stdout)
        self.assertEqual(st_custom["code"], {"lines": 25, "limit": 20})
        self.assertEqual(json.loads(self.ceo("board", "--name", "repo").stdout)["status"], st_custom)

    def test_tick_scale_lifecycle_merges_open_guard_revisions_cuts_and_completion(self):
        (self.repo / "intents").mkdir()
        (self.repo / "intents" / "keep-small.md").write_text(
            "# Keep small\n\n## Map\n\n### Budget\n- plans/budget.md — Keep code small.\n  - Slim code #s1\n"
        )
        (self.repo / "app.py").write_text("x = 1\n" * 25)
        (self.repo / "ceo.toml").write_text(
            (self.repo / "ceo.toml").read_text()
            + "code_limit = 20\n"
            + 'code_limit_serves = "intents/keep-small.md #s1 part"\n'
        )
        self.commit_all("seed keyed intent over limit before any merge")

        # No merge yet -> tick files nothing.
        self.assertEqual(self.ceo("tick", "--worker", self.fail_worker(), "--reviewer", self.model("clean")).returncode, 0)
        self.assertEqual(self.slim_orders_on_origin(), [])

        # Merge under limit (15 <= 20), with 40 lines each in test_extra.py and tools/big.py -> files nothing.
        self.merge_order("001-under", 15, extra_files=("test_extra.py", "tools/big.py"))
        self.assertEqual(self.ceo("tick", "--worker", self.fail_worker(), "--reviewer", self.model("clean")).returncode, 0)
        self.assertEqual(self.slim_orders_on_origin(), [])

        # Merge over limit (25 > 20) -> files one slimming order with custom Serves: header.
        self.merge_order("002-over", 25)
        self.assertEqual(self.ceo("tick", "--worker", self.fail_worker(), "--reviewer", self.model("clean")).returncode, 0)
        slims = self.slim_orders_on_origin()
        self.assertEqual(len(slims), 1, slims)
        slim_path = slims[0]
        slim_slug = Path(slim_path).stem
        self.wait_run(slim_slug)

        slim_text = self.git("show", f"origin/main:{slim_path}")
        self.assertIn("Serves: intents/keep-small.md #s1 part", slim_text)
        self.assertIn("dead code", slim_text.lower())
        self.assertIn("reformatting", slim_text.lower())
        self.assertIn("joining lines", slim_text.lower())
        _, slim_block, _ = ceo.parse_order(slim_text)

        # Done when fails on 25 > 20 and passes on 20 <= 20.
        with tempfile.TemporaryDirectory() as check_tmp:
            clone_dir = Path(check_tmp) / "clone"
            self.git("pull", "-q", "--ff-only", "origin", "main")
            subprocess.run(["git", "clone", "-q", str(self.repo), str(clone_dir)], env=self.env, check=True)
            bad = subprocess.run(["bash", "-c", slim_block], cwd=clone_dir, env=self.env, capture_output=True, text=True)
            self.assertNotEqual(bad.returncode, 0, bad.stdout + bad.stderr)
            (clone_dir / "app.py").write_text("x = 1\n" * 20)
            subprocess.run(["git", "add", "--", "app.py"], cwd=clone_dir, env=self.env, check=True)
            subprocess.run(["git", "commit", "-qm", "remove dead lines"], cwd=clone_dir, env=self.env, check=True)
            good = subprocess.run(["bash", "-c", slim_block], cwd=clone_dir, env=self.env, capture_output=True, text=True)
            self.assertEqual(good.returncode, 0, good.stdout + good.stderr)

        # Repeated tick and another merge while open -> still at most one slimming order.
        self.assertEqual(self.ceo("tick", "--worker", self.fail_worker(), "--reviewer", self.model("clean")).returncode, 0)
        self.merge_order("004-over-again", 30)
        self.assertEqual(self.ceo("tick", "--worker", self.fail_worker(), "--reviewer", self.model("clean")).returncode, 0)
        self.assertEqual(self.slim_orders_on_origin(), [slim_path])

        # Cutting the slimming order alone (non-merge commit) does NOT trigger a new slimming order.
        self.git("pull", "-q", "--ff-only", "origin", "main")
        (self.repo / slim_path).with_suffix(".cut").write_text("Cut for test.\n")
        self.commit_all("cut slimming order")
        self.assertEqual(self.ceo("tick", "--worker", self.fail_worker(), "--reviewer", self.model("clean")).returncode, 0)
        self.assertEqual(self.slim_orders_on_origin(), [slim_path])

        # An open revision (Revises: <slim_path>) blocks filing a new slimming order even after a new merge.
        rev_path = "orders/005-slim-revised.md"
        (self.repo / rev_path).write_text(
            f"# Slim revised\n\nORDER: 005\nROUND: 1\nRevises: {slim_path}\n\n"
            "## Goal\nRevised slimming order.\n\n"
            "## Done when\n```bash\nfalse\n```\n\n## Not asked\nNothing else.\n"
        )
        self.commit_all("file open revision of slimming order")
        self.merge_order("006-over-with-rev", 29)
        self.assertEqual(self.ceo("tick", "--worker", self.fail_worker(), "--reviewer", self.model("clean")).returncode, 0)
        self.assertEqual(self.slim_orders_on_origin(), [slim_path])
        self.wait_run("005-slim-revised")

        # Cut the revision, switch to default Serves: on top, land a new merge -> files ONE new slimming order.
        self.git("pull", "-q", "--ff-only", "origin", "main")
        (self.repo / rev_path).with_suffix(".cut").write_text("Cut revision.\n")
        (self.repo / "ceo.toml").write_text(
            "".join(line for line in (self.repo / "ceo.toml").read_text().splitlines(True) if not line.startswith("code_limit_serves"))
        )
        self.commit_all("cut revision and use default serves")
        self.merge_order("007-still-over", 28)
        self.assertEqual(self.ceo("tick", "--worker", self.writer_cmd("slim2", 18), "--reviewer", self.model("clean")).returncode, 0)
        slims_now = self.slim_orders_on_origin()
        self.assertEqual(len(slims_now), 2, slims_now)
        slim2_path = slims_now[-1]
        slim2_slug = Path(slim2_path).stem
        self.assertIn("Serves: on top", self.git("show", f"origin/main:{slim2_path}"))
        self.wait_run(slim2_slug, state="done")

        # Review and merge slim2 bringing lines to 18 <= 20 -> next tick files nothing.
        rev2 = self.ceo("review", slim2_path, "--reviewer", self.model("clean"))
        self.assertEqual(rev2.returncode, 0, rev2.stdout + rev2.stderr)
        doored2 = self.door()
        self.assertEqual(doored2.returncode, 0, doored2.stdout + doored2.stderr)
        self.assertTrue(self.settled(slim2_slug), self.read(slim2_slug))
        self.assertEqual(self.ceo("tick", "--worker", self.fail_worker(), "--reviewer", self.model("clean")).returncode, 0)
        self.assertEqual(self.slim_orders_on_origin(), slims_now)

    def test_worker_preference_and_missing_intent_retries(self):
        # Worker preference: neon-high over opus-high when configured and startable.
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        neon_bin, opus_bin, codex_bin = bin_dir / "neon-high", bin_dir / "opus-high", bin_dir / "codex"
        for wrapper in (neon_bin, opus_bin):
            wrapper.write_text("#!/bin/sh\ncat >/dev/null\nexit 1\n")
            wrapper.chmod(0o755)
        codex_bin.write_text(f"#!{sys.executable}\n{self.stub.read_text()}")
        codex_bin.chmod(0o755)
        (self.repo / "app.py").write_text("x = 1\n" * 10)
        (self.repo / "ceo.toml").write_text(
            (self.repo / "ceo.toml").read_text()
            + "code_limit = 20\n"
            + 'code_limit_serves = "intents/missing.md #m1 part"\n'
            + "[workers]\n"
            + f'opus-high = {json.dumps(str(opus_bin))}\n'
            + f'neon-high = {json.dumps(str(neon_bin))}\n'
            + "[vendor]\n"
            + 'neon-high = "google"\n'
            + 'opus-high = "claude"\n'
            + "[reviewers]\n"
            + f'google = {json.dumps(shlex.join([str(codex_bin), "clean"]))}\n'
            + f'claude = {json.dumps(shlex.join([str(codex_bin), "clean"]))}\n'
        )
        self.commit_all("configure workers and missing intent serves")
        self.merge_order("001-over", 25)

        # Missing intent refuses without writing .ceo/scale.json, so fixing intents/ retries on the same merge.
        tick_bad = self.ceo("tick", "--worker", self.fail_worker(), "--reviewer", self.model("clean"))
        self.assertEqual(tick_bad.returncode, 0, tick_bad.stderr)
        self.assertIn("ceo: scale:", tick_bad.stdout)
        self.assertEqual(self.slim_orders_on_origin(), [])
        self.assertFalse((self.repo / ".ceo" / "scale.json").exists())

        (self.repo / "intents").mkdir()
        (self.repo / "intents" / "missing.md").write_text(
            "# Missing\n\n## Map\n\n### One\n- plans/one.md — One.\n  - Step #m1\n"
        )
        self.commit_all("add intent so scale retries")
        tick_ok = self.ceo("tick", "--worker", self.fail_worker(), "--reviewer", self.model("clean"))
        self.assertEqual(tick_ok.returncode, 0, tick_ok.stderr)
        slims = self.slim_orders_on_origin()
        self.assertEqual(len(slims), 1, slims)
        slim_text = self.git("show", f"origin/main:{slims[0]}")
        self.assertEqual(ceo.parse_order(slim_text)[2], "neon-high")
        self.wait_run(Path(slims[0]).stem)

        # Without neon-high configured, slim_order falls back to opus-high.
        (self.repo / "ceo.toml").write_text(
            "".join(line for line in (self.repo / "ceo.toml").read_text().splitlines(True) if not line.startswith("neon-high"))
        )
        _, opus_text = ceo_scale.slim_order(self.repo, "origin/main", 25, 20, "a" * 40, "on top")
        self.assertEqual(ceo.parse_order(opus_text)[2], "opus-high")

    def merge_lines(self, repo, lines_count, branch="piece", limit=None):
        """Commit a non-fast-forward merge setting app.py (and optionally code_limit) and push to origin."""
        ceo.git("switch", "-qc", branch, cwd=repo, check=True)
        (repo / "app.py").write_text("x = 1\n" * lines_count)
        paths = ["app.py"]
        if limit is not None:
            toml = repo / "ceo.toml"
            kept = [ln for ln in toml.read_text().splitlines(True) if not ln.startswith("code_limit")]
            toml.write_text("".join(kept) + f"code_limit = {limit}\n")
            paths.append("ceo.toml")
        ceo.git("add", "--", *paths, cwd=repo, check=True)
        ceo.git("commit", "-qm", f"set {lines_count} lines", cwd=repo, check=True)
        ceo.git("switch", "-q", "main", cwd=repo, check=True)
        ceo.git("merge", "-q", "--no-ff", "-m", f"merge {lines_count} lines", branch, cwd=repo, check=True)
        ceo.git("branch", "-D", branch, cwd=repo, check=True)
        ceo.git("push", "-q", "origin", "main", cwd=repo, check=True)
        return ceo.git("rev-parse", "HEAD", cwd=repo, check=True).stdout.strip()

    def clone_tick(self, name):
        """Clone self.origin into a separate checkout with git maintenance disabled."""
        tick = self.tmp / name
        ceo.git("clone", "-q", str(self.origin), str(tick), cwd=self.tmp, check=True)
        for key, value in (("gc.auto", "0"), ("maintenance.auto", "false")):
            ceo.git("config", key, value, cwd=tick, check=True)
        return tick

    def fetch(self, repo):
        ceo.git("fetch", "-q", "origin", "main", cwd=repo, check=True)

    def pull(self, repo):
        ceo.git("pull", "-q", "--ff-only", "origin", "main", cwd=repo, check=True)

    def scale_state(self, repo):
        return ceo.read_json(repo / ".ceo" / "scale.json")

    def test_refreshed_main_records_latest_merge_for_order_and_state(self):
        (self.repo / "ceo.toml").write_text((self.repo / "ceo.toml").read_text() + "code_limit = 2\n")
        (self.repo / "app.py").write_text("x = 1\n")
        self.commit_all("seed small code_limit")
        first_merge = self.merge_lines(self.repo, 3)

        tick = self.clone_tick("tick-race")
        ref = "refs/remotes/origin/main"
        self.assertEqual(ceo.git("rev-parse", ref, cwd=tick, check=True).stdout.strip(), first_merge)

        # A newer merge lands on origin/main after tick fetched first_merge.
        newer_merge = self.merge_lines(self.repo, 4)
        ceo_scale.scale_moves(tick, ref)
        self.pull(tick)
        orders = sorted((tick / "orders").glob("*-slim-code.md"))
        self.assertEqual(len(orders), 1, orders)
        order_text = orders[0].read_text()
        self.assertIn("reached 4 lines", order_text)
        self.assertIn(newer_merge, order_text)
        self.assertNotIn(first_merge, order_text)
        self.assertEqual(self.scale_state(tick), {"merge": newer_merge, "lines": 4, "limit": 2})

        # Cutting that slimming order alone (no new merge) must not file another slimming order.
        orders[0].with_suffix(".cut").write_text("Cut.\n")
        ceo.git("add", "--", str(orders[0].with_suffix(".cut").relative_to(tick)), cwd=tick, check=True)
        ceo.git("commit", "-qm", "cut slimming order", cwd=tick, check=True)
        ceo.git("push", "-q", "origin", "main", cwd=tick, check=True)
        ceo_scale.scale_moves(tick, ref)
        self.assertEqual(sorted((tick / "orders").glob("*-slim-code.md")), orders)

        # Another case under the same rule: refreshed main already has an open slimming order from a newer merge.
        self.pull(self.repo)
        third_merge = self.merge_lines(self.repo, 5)
        self.fetch(tick)
        self.assertEqual(ceo.git("rev-parse", ref, cwd=tick, check=True).stdout.strip(), third_merge)

        fourth_merge = self.merge_lines(self.repo, 6)
        other_path, other_text = ceo_scale.slim_order(self.repo, "HEAD", 6, 2, fourth_merge, "on top")
        (self.repo / other_path).write_text(other_text)
        self.commit_all("another host files slimming order on fourth_merge")

        ceo_scale.scale_moves(tick, ref)
        self.assertEqual(self.scale_state(tick), {"merge": fourth_merge, "lines": 6, "limit": 2})
        self.assertEqual(self.slim_orders_on_origin(), [f"orders/{orders[0].name}", other_path])

        # Cutting that open slimming order with no further merge must not trigger another filing.
        (self.repo / other_path).with_suffix(".cut").write_text("Cut.\n")
        self.commit_all("cut other host slimming order")
        self.fetch(tick)
        ceo_scale.scale_moves(tick, ref)
        self.assertEqual(self.slim_orders_on_origin(), [f"orders/{orders[0].name}", other_path])

        # Refreshed main dropping back under limit records the newer merge and files nothing.
        self.merge_lines(self.repo, 5)
        self.fetch(tick)
        under_merge = self.merge_lines(self.repo, 1)
        ceo_scale.scale_moves(tick, ref)
        self.assertEqual(self.scale_state(tick), {"merge": under_merge, "lines": 1, "limit": 2})
        self.assertEqual(self.slim_orders_on_origin(), [f"orders/{orders[0].name}", other_path])

    def test_uncommitted_cuts_on_disk_do_not_hide_open_slim_order_or_successors(self):
        (self.repo / "ceo.toml").write_text((self.repo / "ceo.toml").read_text() + "code_limit = 2\n")
        (self.repo / "app.py").write_text("x = 1\n")
        self.commit_all("seed small code_limit")
        ref = "refs/remotes/origin/main"

        # Case 1: uncommitted .cut on the slimming order itself does not allow a second slimming order.
        self.merge_lines(self.repo, 3)
        ceo_scale.scale_moves(self.repo, ref)
        first, = sorted((self.repo / "orders").glob("*-slim-code.md"))
        self.merge_lines(self.repo, 4)
        first_cut = first.with_suffix(".cut")
        first_cut.write_text("Cut on this checkout only.\n")

        ceo_scale.scale_moves(self.repo, ref)
        self.fetch(self.repo)
        committed = ceo_scale.order_snapshot(self.repo, ref, disk=False)
        open_orders = [p for p, fam in ceo_scale.order_families(committed).items() if not fam["finished"]]
        self.assertEqual(open_orders, [f"orders/{first.name}"])
        first_cut.unlink()

        # Case 2: uncommitted .cut on an open fix round successor (REPLACES) blocks a new slimming order.
        first_rel = f"orders/{first.name}"
        num = first.name.split("-", 1)[0]
        round2 = self.repo / "orders" / f"{num}-round-2.md"
        first_cut.write_text("Superseded by round 2.\n")
        round2.write_text(
            f"# Slim round 2\n\nORDER: {num}\nROUND: 2\nREPLACES: {first_rel}\n\n"
            "## Goal\nFix round.\n\n## Done when\n```bash\nfalse\n```\n\n## Not asked\nNothing else.\n"
        )
        self.commit_all("commit cut and open fix round")
        self.merge_lines(self.repo, 5)
        round2_cut = round2.with_suffix(".cut")
        round2_cut.write_text("Uncommitted cut of round 2.\n")

        ceo_scale.scale_moves(self.repo, ref)
        self.assertEqual(self.slim_orders_on_origin(), [first_rel])
        round2_cut.unlink()

        # Case 3: uncommitted .cut on an open revision successor (Revises) blocks a new slimming order.
        round2_cut.write_text("Cut round 2.\n")
        rev_order = self.repo / "orders" / "002-slim-revised.md"
        rev_order.write_text(
            f"# Slim revised\n\nORDER: 002\nROUND: 1\nRevises: {first_rel}\n\n"
            "## Goal\nRevision.\n\n## Done when\n```bash\nfalse\n```\n\n## Not asked\nNothing else.\n"
        )
        self.commit_all("commit cut of round 2 and open revision")
        self.merge_lines(self.repo, 6)
        rev_cut = rev_order.with_suffix(".cut")
        rev_cut.write_text("Uncommitted cut of revision.\n")

        ceo_scale.scale_moves(self.repo, ref)
        self.assertEqual(self.slim_orders_on_origin(), [first_rel])
        rev_cut.unlink()

        # Case 4: refreshed main inside record_on_main also ignores an uncommitted .cut on disk.
        rev_cut.write_text("Cut revision on origin.\n")
        self.commit_all("cut revision so no slimming order is open")
        seventh_merge = self.merge_lines(self.repo, 7)
        tick = self.clone_tick("tick-cut")
        self.assertEqual(ceo.git("rev-parse", ref, cwd=tick, check=True).stdout.strip(), seventh_merge)

        second_path, second_text = ceo_scale.slim_order(self.repo, "HEAD", 7, 2, seventh_merge, "on top")
        (self.repo / second_path).write_text(second_text)
        self.commit_all("file second slimming order on origin/main")
        (tick / second_path).parent.mkdir(exist_ok=True)
        (tick / second_path).with_suffix(".cut").write_text("Uncommitted cut in tick checkout.\n")

        ceo_scale.scale_moves(tick, ref)
        self.assertEqual(self.slim_orders_on_origin(), [first_rel, second_path])

    def test_concurrent_fetch_keeps_merge_id_and_line_count_from_same_snapshot(self):
        (self.repo / "ceo.toml").write_text((self.repo / "ceo.toml").read_text() + "code_limit = 2\n")
        (self.repo / "app.py").write_text("x = 1\n")
        self.commit_all("seed small code_limit")
        ref = "refs/remotes/origin/main"
        self.merge_lines(self.repo, 3)

        # Open-order path: fetch advancing origin/main after latest_merge cannot pair older merge with newer count.
        tick = self.clone_tick("tick-overlap")
        ceo_scale.scale_moves(tick, ref)
        first, = sorted((tick / "orders").glob("*-slim-code.md"))
        self.pull(self.repo)
        older = self.merge_lines(self.repo, 4)
        self.fetch(tick)
        newer = self.merge_lines(self.repo, 5)

        real_latest, fetched = ceo_scale.latest_merge, []

        def fetch_after_latest(repo, source):
            found = real_latest(repo, source)
            if not fetched:
                fetched.append(source)
                self.fetch(repo)
            return found

        with patch.object(ceo_scale, "latest_merge", fetch_after_latest):
            ceo_scale.scale_moves(tick, ref)
        self.assertEqual(self.scale_state(tick), {"merge": older, "lines": 4, "limit": 2})

        # Next pass weighs newer (with first still open), so cutting first alone files nothing.
        ceo_scale.scale_moves(tick, ref)
        self.assertEqual(self.scale_state(tick), {"merge": newer, "lines": 5, "limit": 2})
        first_rel = f"orders/{first.name}"
        (self.repo / first_rel).with_suffix(".cut").write_text("Cut.\n")
        self.commit_all("cut open slimming order")
        self.fetch(tick)
        ceo_scale.scale_moves(tick, ref)
        self.assertEqual(self.slim_orders_on_origin(), [first_rel])

        # Under-limit path (same rule, no open slimming order): pinned snapshot avoids mixing older merge with newer count.
        under_old = self.merge_lines(self.repo, 2, limit=5)
        tick2 = self.clone_tick("tick-overlap-under")
        self.merge_lines(self.repo, 4)
        fetched.clear()
        with patch.object(ceo_scale, "latest_merge", fetch_after_latest):
            ceo_scale.scale_moves(tick2, ref)
        self.assertEqual(self.scale_state(tick2), {"merge": under_old, "lines": 2, "limit": 5})

        # Over-to-under race: pinned over-limit snapshot refreshes via record_on_main and saves newer merge with newer count.
        self.merge_lines(self.repo, 6)
        self.fetch(tick2)
        drop_new = self.merge_lines(self.repo, 3)
        fetched.clear()
        with patch.object(ceo_scale, "latest_merge", fetch_after_latest):
            ceo_scale.scale_moves(tick2, ref)
        self.assertEqual(self.scale_state(tick2), {"merge": drop_new, "lines": 3, "limit": 5})
        self.assertEqual(self.slim_orders_on_origin(), [first_rel])

    def test_snapshot_code_limit_applies_on_refreshed_and_fetched_merges(self):
        (self.repo / "ceo.toml").write_text((self.repo / "ceo.toml").read_text() + "code_limit = 5\n")
        (self.repo / "app.py").write_text("x = 1\n")
        self.commit_all("seed limit 5")
        ref = "refs/remotes/origin/main"

        # Case 1: refreshed merge lowers code_limit from 5 to 3 while tick checkout still has 5.
        self.merge_lines(self.repo, 6, limit=5)
        tick = self.clone_tick("tick-lower-refresh")
        newer = self.merge_lines(self.repo, 4, limit=3)
        ceo_scale.scale_moves(tick, ref)
        self.assertEqual(self.scale_state(tick), {"merge": newer, "lines": 4, "limit": 3})
        self.pull(tick)
        ceo_scale.scale_moves(tick, ref)
        slims = self.slim_orders_on_origin()
        self.assertEqual(len(slims), 1, slims)
        self.assertIn("reached 4 lines (1 over `code_limit` of 3)", self.git("show", f"origin/main:{slims[0]}"))

        # Case 2 (same rule, non-refreshed fetched merge): fetched merge lowers code_limit while checkout stays stale.
        self.pull(self.repo)
        (self.repo / slims[0]).with_suffix(".cut").write_text("Cut.\n")
        self.commit_all("cut first slim")
        under = self.merge_lines(self.repo, 4, limit=5)
        tick2 = self.clone_tick("tick-lower-fetch")
        ceo_scale.scale_moves(tick2, ref)
        self.assertEqual(self.scale_state(tick2), {"merge": under, "lines": 4, "limit": 5})
        lowered = self.merge_lines(self.repo, 4, limit=3)
        self.fetch(tick2)
        ceo_scale.scale_moves(tick2, ref)
        self.assertEqual(self.scale_state(tick2), {"merge": lowered, "lines": 4, "limit": 3})
        slims2 = self.slim_orders_on_origin()
        self.assertEqual(len(slims2), 2, slims2)
        self.assertIn("reached 4 lines (1 over `code_limit` of 3)", self.git("show", f"origin/main:{slims2[-1]}"))

        # Case 3 (same rule, opposite direction): refreshed merge raises code_limit so lines are within limit.
        self.pull(self.repo)
        (self.repo / slims2[-1]).with_suffix(".cut").write_text("Cut.\n")
        self.commit_all("cut second slim")
        self.merge_lines(self.repo, 6, limit=5)
        tick3 = self.clone_tick("tick-raise-refresh")
        raised = self.merge_lines(self.repo, 7, limit=10)
        ceo_scale.scale_moves(tick3, ref)
        self.assertEqual(self.scale_state(tick3), {"merge": raised, "lines": 7, "limit": 10})
        self.assertEqual(self.slim_orders_on_origin(), slims2)

        # Case 4: deleting tracked ceo.toml on origin/main ignores stale checkout file; untracked disk ceo.toml still applies.
        ceo.git("rm", "-q", "ceo.toml", cwd=self.repo, check=True)
        ceo.git("commit", "-qm", "drop tracked ceo.toml", cwd=self.repo, check=True)
        ceo.git("push", "-q", "origin", "main", cwd=self.repo, check=True)
        self.fetch(tick3)
        self.assertEqual(ceo_scale.snapshot_settings(tick3, ref), {})
        self.pull(tick3)
        (tick3 / "ceo.toml").write_text("code_limit = 9\n")
        self.assertEqual(ceo_scale.snapshot_settings(tick3, ref), {"code_limit": 9})


if __name__ == "__main__":
    unittest.main()
