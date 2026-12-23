"""Quota fallback via ceo.toml's [else] table: routed starts, chains, cycles, records, events and reviews."""
import json
import os
import shlex
import subprocess
import sys
import unittest
from pathlib import Path

import ceo
from test_ceo import order_text
from test_tick import TickCase
from test_worker_choice import CLI, STUB


class QuotaRoute(TickCase):
    def setUp(self):
        super().setUp()
        self.bin = self.tmp / "models"
        self.bin.mkdir()
        for name in ("astra", "codex", "gem", "other"):
            (self.bin / name).write_text(f"#!{sys.executable}\n{STUB}")
            (self.bin / name).chmod(0o755)

    def cmd(self, name, *args):
        return shlex.join([str(self.bin / name), *args])

    def conf(self, *, anthropic=2, openai=80, google=None, extra=(), reviewers=None, fallback=("astra = \"codex\"",)):
        quotas = []
        for vendor, left in (("anthropic", anthropic), ("openai", openai), ("google", google)):
            if left is not None:
                cmd = f"echo {left}" if isinstance(left, (int, float)) else left
                quotas.append(f'quota_cmd.{vendor} = "{cmd}"')
        revs = reviewers or [
            f'anthropic = "{self.cmd("codex", "--review")}"',
            f'openai = "{self.cmd("gem")}"',
            f'google = "{self.cmd("other", "--review")}"',
        ]
        lines = [
            "disk_floor_gb = 0", "ram_floor_gb = 0", "load_cap = 0", 'night = ""', 'cleaner = ""',
            *quotas, *extra,
            "[workers]",
            f'astra = "{self.cmd("astra")}"',
            f'codex = "{self.cmd("codex")}"',
            f'gem = "{self.cmd("gem")}"',
            "[vendor]", 'astra = "anthropic"', 'codex = "openai"', 'gem = "google"',
            "[reviewers]", *revs,
        ]
        if fallback:
            lines += ["[else]", *fallback]
        (self.repo / "ceo.toml").write_text("\n".join(lines) + "\n")

    def named(self, slug, worker="astra", title="Routed"):
        self.commit_order(f"{slug}.md", order_text("test -f built", title=title) + f"\n## Worker\n{worker}\n")

    def routed_events(self, slug):
        path = self.repo / ".ceo" / "events.jsonl"
        rows = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
        return [row for row in rows if row.get("event") == "routed" and row.get("slug") == slug]

    def test_tick_routes_a_dry_builder_records_it_and_reviews_with_the_routed_builders_vendor(self):
        self.conf(anthropic=2, openai=80)
        self.named("050-routed")
        run = self.run_dir("050-routed")
        self.wait_for(lambda: self.tick() is not None and (run / "result.json").exists(), "the routed run ended")
        result = self.read("050-routed")
        self.assertEqual((result["state"], result["worker"], result.get("routed")),
                         ("done", self.cmd("codex"), "astra -> codex"))
        self.assertEqual((self.repo / result["worktree"] / "built").read_text(), "codex\n")
        events = self.routed_events("050-routed")
        self.assertEqual(len(events), 1, events)
        self.assertIn("astra -> codex", events[0]["sentence"])
        self.wait_for(lambda: self.tick() is not None and (run / "review.json").exists(), "the routed run was reviewed")
        review = self.read("050-routed", "review.json")
        self.assertEqual((review["verdict"], review["reviewer"]["command"]), ("survives", self.cmd("gem")))
        self.assertIn("marker: gem ran as the reviewer", (run / "review.log").read_text())

    def test_direct_run_and_review_route_and_follow_a_multi_hop_chain(self):
        self.conf(anthropic=2, openai=1, google=70, fallback=('astra = "codex"', 'codex = "gem"'))
        self.named("051-chain", title="Chain")
        done = self.ceo("run", "orders/051-chain.md")
        self.assertEqual(done.returncode, 0, done.stderr)
        result = self.read("051-chain")
        self.assertEqual((result["state"], result["worker"], result.get("routed")),
                         ("done", self.cmd("gem"), "astra -> gem"))
        self.assertEqual((self.repo / result["worktree"] / "built").read_text(), "gem\n")
        self.assertEqual(len(self.routed_events("051-chain")), 1)
        review = self.ceo("review", "orders/051-chain.md")
        self.assertEqual(review.returncode, 0, review.stderr)
        rec = self.read("051-chain", "review.json")
        self.assertEqual((rec["verdict"], rec["reviewer"]["command"]), ("survives", self.cmd("other", "--review")))
        self.assertIn("marker: other ran as the reviewer", (self.run_dir("051-chain") / "review.log").read_text())

    def test_dry_chain_cycle_and_self_loop_hold_with_capacity_reason_and_start_nothing(self):
        cases = (
            ("052-dry", ('astra = "codex"',)),
            ("053-cycle", ('astra = "codex"', 'codex = "astra"')),
            ("054-self", ('astra = "astra"',)),
            ("055-empty-else", ('astra = ""',)),
            ("056-no-else", ()),
        )
        for slug, fallback in cases:
            with self.subTest(slug=slug):
                self.conf(anthropic=2, openai=1, fallback=fallback)
                self.named(slug)
                run = self.ceo("run", f"orders/{slug}.md")
                self.assertEqual((run.returncode, run.stderr),
                                 (2, "ceo: refused: the anthropic quota is at 2 %, under its floor of 5 %.\n"))
                self.assertFalse(self.run_dir(slug).exists())
        self.conf(anthropic=2, openai=1, fallback=('astra = "codex"', 'codex = "astra"'))
        out = self.tick()
        self.assertIn("the anthropic quota is at 2 %, under its floor of 5 %", out)
        for slug, _ in cases:
            self.assertFalse(self.run_dir(slug).exists())
            ready = ceo.read_json(self.repo / ".ceo" / "ready" / f"{slug}.json")
            self.assertTrue(ceo.FLOOR.match(ready.get("reason", "")), ready)

    def test_named_builder_with_quota_is_not_routed_even_when_else_exists(self):
        self.conf(anthropic=50, openai=80)
        self.named("057-plenty")
        done = self.ceo("run", "orders/057-plenty.md")
        self.assertEqual(done.returncode, 0, done.stderr)
        result = self.read("057-plenty")
        self.assertEqual((result["state"], result["worker"]), ("done", self.cmd("astra")))
        self.assertNotIn("routed", result)
        self.assertEqual(self.routed_events("057-plenty"), [])
        review = self.ceo("review", "orders/057-plenty.md")
        self.assertEqual(review.returncode, 0, review.stderr)
        self.assertEqual(self.read("057-plenty", "review.json")["reviewer"]["command"], self.cmd("codex", "--review"))

    def test_unmetered_fallback_is_admitted_while_unreadable_quota_and_bad_else_refuse(self):
        self.conf(anthropic=2, openai=None)  # no quota_cmd.openai: admitted
        self.named("058-unmetered")
        done = self.ceo("run", "orders/058-unmetered.md")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.read("058-unmetered").get("routed"), "astra -> codex")

        self.conf(anthropic="echo plenty", openai=80)  # unreadable quota is not under floor
        self.named("059-unread")
        bad = self.ceo("run", "orders/059-unread.md")
        self.assertEqual(bad.returncode, 2)
        self.assertIn("the anthropic quota cannot be read", bad.stderr)
        self.assertFalse(self.run_dir("059-unread").exists())

        self.conf(anthropic=2, openai=80, fallback=("astra = 42",))
        self.named("060-bad-else")
        bad = self.ceo("run", "orders/060-bad-else.md")
        self.assertEqual(bad.returncode, 2)
        self.assertIn("else.astra in ceo.toml must be a builder name", bad.stderr)
        self.assertFalse(self.run_dir("060-bad-else").exists())

        self.conf(anthropic=2, openai=80, reviewers=[f'anthropic = "{self.cmd("codex")}"', f'openai = "{self.cmd("codex")}"'])
        self.named("061-same-vendor")
        bad = self.ceo("run", "orders/061-same-vendor.md")
        self.assertEqual(bad.returncode, 2)
        self.assertIn("both of the vendor openai", bad.stderr)
        self.assertFalse(self.run_dir("061-same-vendor").exists())

    def test_dry_named_builders_failed_login_does_not_block_routing_to_healthy_fallback(self):
        kept = self.tmp / "probe.jsonl"
        (self.bin / "claude").write_text(f"#!{sys.executable}\nKEPT = {str(kept)!r}\nFAILS = True\n{CLI}")
        (self.bin / "claude").chmod(0o755)
        (self.repo / "ceo.toml").write_text("\n".join([
            "disk_floor_gb = 0", "ram_floor_gb = 0", "load_cap = 0", 'night = ""', 'cleaner = ""',
            'quota_cmd.claude = "echo 0"', 'quota_cmd.openai = "echo 80"',
            "[workers]", f'opus = "{self.cmd("claude")}"', f'codex = "{self.cmd("codex")}"',
            "[vendor]", 'codex = "openai"', 'gem = "google"',
            "[reviewers]", f'claude = "{self.cmd("codex", "--review")}"', f'openai = "{self.cmd("gem")}"',
            "[else]", 'opus = "codex"']) + "\n")
        self.named("062-spent-login", worker="opus")
        run = self.run_dir("062-spent-login")
        self.wait_for(lambda: self.tick("--worker", self.cmd("codex")) is not None and (run / "result.json").exists(),
                      "routed run finished without probing spent dry builder")
        self.assertEqual(self.read("062-spent-login").get("routed"), "opus -> codex")
        self.assertFalse(kept.exists(), "the dry builder's login was probed before routing")

    def test_recovery_preserves_routed_so_review_picks_the_routed_builders_vendor(self):
        self.conf(anthropic=2, openai=80)
        self.named("063-recover")
        slug = "063-recover"
        base = self.git("rev-parse", "HEAD")
        wt = self.repo / ".ceo" / "wt" / slug
        run_dir = self.repo / ".ceo" / "runs" / slug
        locks = self.repo / ".ceo" / "locks"
        locks.mkdir(parents=True, exist_ok=True)
        run_dir.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "worktree", "add", "-q", "--no-track", "-b", f"order/{slug}", str(wt), base],
                       cwd=self.repo, env=self.env, check=True)
        (wt / "built").write_text("codex\n")
        subprocess.run(["git", "add", "built"], cwd=wt, env=self.env, check=True)
        subprocess.run(["git", "commit", "-qm", "built by codex"], cwd=wt, env=self.env, check=True)
        (run_dir / "worker.log").write_text(f"\n== ceo 2026-12-16T00:00:00+00:00: worker starts: {self.cmd('codex')}\n")
        ceo.write_json(locks / f"{slug}.json", {
            "order": f"orders/{slug}.md", "title": "Routed", "started": "2026-12-16T00:00:00+00:00",
            "boot": ceo.boot(), "done_when": "test -f built\n", "groups": [], "base": base,
            "worker": self.cmd("codex"), "routed": "astra -> codex",
        })
        (locks / f"{slug}.run").touch()
        self.wait_for(lambda: self.tick() is not None and (run_dir / "review.json").exists(),
                      "recovered routed run was reviewed by the right vendor")
        self.assertEqual(self.read(slug).get("routed"), "astra -> codex")
        self.assertEqual(self.read(slug, "review.json")["reviewer"]["command"], self.cmd("gem"))
        self.assertEqual(len(self.routed_events(slug)), 1)

    def test_a_routed_build_is_checked_and_reviewed_for_its_builder_not_the_dry_named_ones_reviewer(self):
        sol = Path(self.env["CEO_HOME"]) / "bin" / "sol"  # no openai line: Sol, of openai, would review codex
        sol.parent.mkdir(parents=True)
        sol.write_bytes((self.bin / "codex").read_bytes())
        sol.chmod(0o755)
        reviewers = [f'anthropic = "{self.cmd("gem")}"']
        self.conf(anthropic=80, openai=2, reviewers=reviewers, fallback=('codex = "astra"',))
        self.named("065-dry-named-reviewer", worker="codex")
        done = self.ceo("run", "orders/065-dry-named-reviewer.md")
        self.assertEqual(done.returncode, 0, done.stderr)
        result = self.read("065-dry-named-reviewer")
        self.assertEqual((result["state"], result["worker"], result.get("routed")),
                         ("done", self.cmd("astra"), "codex -> astra"))
        review = self.ceo("review", "orders/065-dry-named-reviewer.md")
        self.assertEqual(review.returncode, 0, review.stderr)
        self.assertEqual(self.read("065-dry-named-reviewer", "review.json")["reviewer"]["command"], self.cmd("gem"))
        # The builder that would build is still checked: codex with quota keeps its same-vendor refusal.
        self.conf(anthropic=80, openai=80, reviewers=reviewers, fallback=('codex = "astra"',))
        self.named("066-healthy-named-reviewer", worker="codex")
        bad = self.ceo("run", "orders/066-healthy-named-reviewer.md")
        self.assertEqual(bad.returncode, 2)
        self.assertIn("both of the vendor openai", bad.stderr)
        self.assertFalse(self.run_dir("066-healthy-named-reviewer").exists())

    def test_a_child_run_whose_chosen_builder_ran_dry_goes_on_along_the_chain(self):
        self.conf(anthropic=2, openai=1, google=80, fallback=('astra = "codex"', 'codex = "gem"'))
        self.named("067-onward")
        done = self.ceo("run", "orders/067-onward.md", "--routed", "codex")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual((self.read("067-onward")["worker"], self.read("067-onward").get("routed")),
                         (self.cmd("gem"), "astra -> gem"))
        self.assertEqual(len(self.routed_events("067-onward")), 1)
        # A chain that comes back to the named builder, whose quota returned meanwhile, builds with it unrouted.
        self.conf(anthropic=50, openai=1, fallback=('astra = "codex"', 'codex = "astra"'))
        self.named("068-back-home")
        done = self.ceo("run", "orders/068-back-home.md", "--routed", "codex")
        self.assertEqual(done.returncode, 0, done.stderr)
        result = self.read("068-back-home")
        self.assertEqual((result["worker"], "routed" in result), (self.cmd("astra"), False))
        self.assertEqual(self.routed_events("068-back-home"), [])

    def test_a_routed_run_that_ends_before_its_worker_still_says_its_route_once(self):
        self.conf()
        self.commit_order("069-unfinished.md", order_text("sleep 30; test -f built", title="Unfinished")
                          + "\n## Worker\nastra\n")
        self.ceo("run", "orders/069-unfinished.md", "--timeout", "2")
        result = self.read("069-unfinished")
        self.assertIn("did not finish", result["reason"])
        self.assertEqual((result["worker_exit"], result.get("routed")), (None, "astra -> codex"))
        self.assertEqual(len(self.routed_events("069-unfinished")), 1)

    def test_a_child_run_wraps_back_to_an_earlier_fallback_when_the_chosen_one_dries_up(self):
        # 3-step chain: tick picks gem, then gem drops under floor while earlier fallback codex recovers.
        marker = ".ceo/gem-read"
        codex_quota = f"if test -f {marker}; then echo 80; else echo 2; fi"
        gem_quota = f"if test -f {marker}; then echo 4; else touch {marker}; echo 6; fi"
        self.conf(anthropic=2, openai=codex_quota, google=gem_quota,
                  fallback=('astra = "codex"', 'codex = "gem"'))
        slug = "070-wrap-earlier"
        self.named(slug)
        out = self.tick("--worker", self.cmd("other"))
        self.assertIn(f"started the run of orders/{slug}.md", out)
        result_path = self.run_dir(slug) / "result.json"
        self.wait_for(result_path.exists, "the child wrapped back to codex and finished")
        result = self.read(slug)
        self.assertEqual((result["state"], result["worker"], result.get("routed")),
                         ("done", self.cmd("codex"), "astra -> codex"))
        self.assertEqual(len(self.routed_events(slug)), 1)
        # Direct --routed where the chosen fallback is dry and the named builder recovered builds unrouted.
        self.conf(anthropic=80, openai=4, fallback=('astra = "codex"',))
        self.named("071-wrap-named")
        done = self.ceo("run", "orders/071-wrap-named.md", "--routed", "codex")
        self.assertEqual(done.returncode, 0, done.stderr)
        recovered = self.read("071-wrap-named")
        self.assertEqual((recovered["state"], recovered["worker"], "routed" in recovered),
                         ("done", self.cmd("astra"), False))
        self.assertEqual(self.routed_events("071-wrap-named"), [])

    def test_a_start_never_launches_a_builder_removed_from_the_named_chain(self):
        # Direct run: fallback is replaced mid-quota-check; the run re-evaluates and builds with the new chain.
        quota = "touch .git/quota-reading; while test -d .git && ! test -f .git/quota-release; do sleep 0.1; done; echo 80"
        self.conf(anthropic=2, openai=quota, google=80, fallback=('astra = "codex"',))
        slug = "072-chain-replaced"
        self.named(slug)
        run = self.ceo_bg("run", f"orders/{slug}.md")
        root = self.repo / ".git"
        reading = root / "quota-reading"
        self.wait_for(lambda: reading.exists() or run.poll() is not None, "run read openai quota", timeout=20)
        self.assertTrue(reading.exists())
        self.conf(anthropic=2, openai=80, google=80, fallback=('astra = "gem"',))
        (root / "quota-release").touch()
        _, err = run.communicate(timeout=20)
        self.assertEqual(run.returncode, 0, err)
        result = self.read(slug)
        self.assertEqual((result["state"], result["worker"], result.get("routed")),
                         ("done", self.cmd("gem"), "astra -> gem"))
        # Stale --routed outside the named builder's current chain is ignored and never launches off-chain builders.
        self.conf(anthropic=2, openai=80, google=80, fallback=('codex = "gem"',))
        self.named("073-stale-routed")
        refused = self.ceo("run", "orders/073-stale-routed.md", "--routed", "codex")
        self.assertEqual(refused.returncode, 2)
        self.assertIn("the anthropic quota is at 2 %, under its floor of 5 %", refused.stderr)
        self.assertFalse(self.run_dir("073-stale-routed").exists())

    def test_admission_validates_the_launched_command_when_a_worker_alias_changes_mid_check(self):
        # Named builder reassigned mid-quota-check in direct run: admission still checks the command it would run.
        quota = "touch .git/quota-reading; while test -d .git && ! test -f .git/quota-release; do sleep 0.1; done; echo 80"
        reviewers = [f'astra = "{self.cmd("astra", "--review")}"', f'google = "{self.cmd("other", "--review")}"']
        self.conf(anthropic=quota, openai=80, google=80, reviewers=reviewers, fallback=())
        slug = "074-named-reassigned"
        self.named(slug)
        run = self.ceo_bg("run", f"orders/{slug}.md")
        root = self.repo / ".git"
        reading = root / "quota-reading"
        self.wait_for(lambda: reading.exists() or run.poll() is not None, "run read anthropic quota", timeout=20)
        self.assertTrue(reading.exists())
        config = self.repo / "ceo.toml"
        config.write_text(config.read_text().replace(f'astra = "{self.cmd("astra")}"', f'astra = "{self.cmd("gem")}"'))
        (root / "quota-release").touch()
        _, err = run.communicate(timeout=20)
        self.assertEqual(run.returncode, 2)
        self.assertIn("both of the vendor anthropic", err)
        self.assertFalse(self.run_dir(slug).exists())
        # Same check in tick when a fallback alias is reassigned mid-quota-check.
        (root / "quota-reading").unlink()
        (root / "quota-release").unlink()
        self.commit_order(f"{slug}.cut", "cut\n")  # still filed, it would read the quota first and {slug2} would start
        reviewers = [f'anthropic = "{self.cmd("codex", "--review")}"', f'codex = "{self.cmd("codex", "--review")}"']
        self.conf(anthropic=2, openai=quota, google=80, reviewers=reviewers)
        slug2 = "075-tick-reassigned"
        self.named(slug2)
        tick = self.ceo_bg("tick", "--worker", self.cmd("other"))
        self.wait_for(lambda: reading.exists() or tick.poll() is not None, "tick read openai quota", timeout=20)
        self.assertTrue(reading.exists())
        config.write_text(config.read_text().replace(f'codex = "{self.cmd("codex")}"', f'codex = "{self.cmd("gem")}"'))
        (root / "quota-release").touch()
        out, _ = tick.communicate(timeout=20)
        self.assertIn(f"orders/{slug2}.md: the order's worker and its reviewer are both of the vendor openai", out)
        self.assertFalse(self.run_dir(slug2).exists())

    def test_refused_and_retried_routed_starts_leave_exactly_one_matching_routed_event(self):
        # A refusal before creating a run leaves no routed event; retrying once cleared leaves one.
        self.conf()
        slug = "076-refused-then-ok"
        self.named(slug)
        self.git("branch", f"order/{slug}", "HEAD")
        refused = self.ceo("run", f"orders/{slug}.md")
        self.assertEqual(refused.returncode, 2)
        self.assertFalse(self.run_dir(slug).exists())
        self.assertEqual(self.routed_events(slug), [])
        self.git("branch", "-D", f"order/{slug}")
        done = self.ceo("run", f"orders/{slug}.md")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.read(slug).get("routed"), "astra -> codex")
        self.assertEqual(len(self.routed_events(slug)), 1)
        # An API-error retry leaves no routed event until the run finishes, matching the final route once.
        flaky = self.bin / "flaky"
        flaky.write_text(f"#!{sys.executable}\nimport sys\nprint('API Error: 529 Overloaded', file=sys.stderr)\nsys.exit(1)\n")
        flaky.chmod(0o755)
        self.conf(anthropic=2, openai=80, google=80, fallback=('astra = "codex"', 'codex = "gem"'))
        config = self.repo / "ceo.toml"
        config.write_text(config.read_text().replace(f'codex = "{self.cmd("codex")}"', f'codex = "{flaky}"')
                          .replace('codex = "openai"', 'codex = "openai"\nflaky = "openai"'))
        slug2 = "077-retry-reroute"
        self.named(slug2)
        first = self.ceo("run", f"orders/{slug2}.md")
        self.assertEqual(self.read(slug2)["state"], "retry", first.stderr)
        self.assertEqual(self.routed_events(slug2), [])
        self.conf(anthropic=2, openai=1, google=80, fallback=('astra = "codex"', 'codex = "gem"'))
        second = self.ceo("run", f"orders/{slug2}.md")
        self.assertEqual(second.returncode, 0, second.stderr)
        final = self.read(slug2)
        self.assertEqual((final["state"], final["worker"], final.get("routed")),
                         ("done", self.cmd("gem"), "astra -> gem"))
        events = self.routed_events(slug2)
        self.assertEqual(len(events), 1, events)
        self.assertIn("astra -> gem", events[0]["sentence"])


if __name__ == "__main__":
    unittest.main()
