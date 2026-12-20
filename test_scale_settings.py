"""Snapshot settings for ceo_scale: working-copy fallbacks and tracked ceo.toml symlinks."""
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import ceo
import ceo_scale
from test_door import DoorCase


class ScaleSettings(DoorCase):
    def merge_changes(self, repo, files, message="merge change", branch="piece"):
        """Commit files on branch, merge --no-ff into main, push when origin exists, and return HEAD."""
        ceo.git("switch", "-qc", branch, cwd=repo, check=True)
        for rel, content in files.items():
            target = repo / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content)
            ceo.git("add", "--", rel, cwd=repo, check=True)
        ceo.git("commit", "-qm", message, cwd=repo, check=True)
        ceo.git("switch", "-q", "main", cwd=repo, check=True)
        ceo.git("merge", "-q", "--no-ff", "-m", message, branch, cwd=repo, check=True)
        ceo.git("branch", "-D", branch, cwd=repo, check=True)
        if ceo.git("remote", cwd=repo, check=True).stdout.strip():
            ceo.git("push", "-q", "origin", "main", cwd=repo, check=True)
        return ceo.git("rev-parse", "HEAD", cwd=repo, check=True).stdout.strip()

    def clone_tick(self, name):
        tick = self.tmp / name
        ceo.git("clone", "-q", str(self.origin), str(tick), cwd=self.tmp, check=True)
        for key, value in (("gc.auto", "0"), ("maintenance.auto", "false")):
            ceo.git("config", key, value, cwd=tick, check=True)
        return tick

    def init_repo(self, name, bare=False):
        repo = self.tmp / name
        args = ["init", "-q", "-b", "main", *(["--bare"] if bare else []), str(repo)]
        ceo.git(*args, cwd=self.tmp, check=True)
        for key, value in (("gc.auto", "0"), ("maintenance.auto", "false")):
            ceo.git("config", key, value, cwd=repo, check=True)
        return repo

    def slim_orders(self, repo, ref):
        listed = ceo.git("ls-tree", "-r", "--name-only", ref, "orders", cwd=repo, check=True).stdout.splitlines()
        return sorted(p for p in listed if p.endswith("-slim-code.md"))

    def test_working_copy_limit_honored_when_tracked_config_leaves_limit_unset(self):
        # Local repo with tracked ceo.toml lacking code_limit; working copy sets code_limit = 2.
        local = self.tmp / "local-limit"
        local.mkdir()
        ceo.git("init", "-q", "-b", "main", cwd=local, check=True)
        for key, value in (("gc.auto", "0"), ("maintenance.auto", "false")):
            ceo.git("config", key, value, cwd=local, check=True)
        config = local / "ceo.toml"
        config.write_text('name = "app"\n')
        (local / ".gitignore").write_text(".ceo/\n")
        (local / "app.py").write_text("x = 1\n")
        ceo.git("add", ".", cwd=local, check=True)
        ceo.git("commit", "-qm", "seed project with tracked name", cwd=local, check=True)
        self.merge_changes(local, {"app.py": "x = 1\n" * 3}, "grow app to three lines")
        config.write_text('name = "app"\ncode_limit = 2\n')

        self.assertEqual(ceo_scale.reading(local), {"lines": 3, "limit": 2})
        ceo_scale.scale_moves(local, "refs/heads/main")
        saved = ceo.read_json(local / ".ceo" / "scale.json")
        self.assertEqual(saved.get("limit"), 2, saved)
        self.assertEqual(self.slim_orders(local, "main"), ["orders/001-slim-code.md"])

    def test_working_copy_limit_and_serves_apply_when_unset_in_commits_but_yield_to_committed_values(self):
        ref = "refs/remotes/origin/main"
        (self.repo / "intents").mkdir()
        (self.repo / "intents" / "keep.md").write_text(
            "# Keep\n\n## Map\n\n### Budget\n- plans/budget.md — Keep small.\n  - Slim #k1\n"
        )
        (self.repo / "ceo.toml").write_text('name = "app"\n')
        (self.repo / "app.py").write_text("x = 1\n")
        self.commit_all("seed tracked config without code_limit")

        tick = self.clone_tick("tick-local-overrides")
        (tick / "ceo.toml").write_text('name = "app"\ncode_limit = 2\ncode_limit_serves = "intents/keep.md #k1 part"\n')

        # Neither HEAD nor origin/main sets code_limit or code_limit_serves: both working-copy values apply.
        first_merge = self.merge_changes(self.repo, {"app.py": "x = 1\n" * 3}, "grow to 3 lines")
        ceo.git("fetch", "-q", "origin", "main", cwd=tick, check=True)
        ceo_scale.scale_moves(tick, ref)
        self.assertEqual(ceo.read_json(tick / ".ceo" / "scale.json"), {"merge": first_merge, "lines": 3, "limit": 2})
        orders = self.slim_orders(tick, ref)
        self.assertEqual(len(orders), 1, orders)
        order_text = ceo.git("show", f"{ref}:{orders[0]}", cwd=tick, check=True).stdout
        self.assertIn("Serves: intents/keep.md #k1 part", order_text)
        self.assertIn("reached 3 lines (1 over `code_limit` of 2)", order_text)

        # Cut that slimming order; next merge explicitly commits code_limit = 4 (wins over working copy 2).
        ceo.git("pull", "-q", "--ff-only", "origin", "main", cwd=self.repo, check=True)
        (self.repo / orders[0]).with_suffix(".cut").write_text("Cut.\n")
        self.commit_all("cut first slimming order")
        committed_merge = self.merge_changes(
            self.repo,
            {"app.py": "x = 1\n" * 3, "ceo.toml": 'name = "app"\ncode_limit = 4\n'},
            "commit limit 4",
        )
        ceo.git("fetch", "-q", "origin", "main", cwd=tick, check=True)
        ceo_scale.scale_moves(tick, ref)
        self.assertEqual(ceo.read_json(tick / ".ceo" / "scale.json"), {"merge": committed_merge, "lines": 3, "limit": 4})
        self.assertEqual(self.slim_orders(tick, ref), orders)

        # When checked-out HEAD sets code_limit = 2 and the newer weighed commit removes it, stale disk 2 is ignored.
        self.merge_changes(
            self.repo,
            {"app.py": "x = 1\n" * 2, "ceo.toml": 'name = "app"\ncode_limit = 2\n'},
            "commit limit 2",
        )
        stale_tick = self.clone_tick("tick-stale-removed-limit")
        removed_merge = self.merge_changes(
            self.repo,
            {"app.py": "x = 1\n" * 4, "ceo.toml": 'name = "app"\n'},
            "remove committed code_limit",
        )
        ceo.git("fetch", "-q", "origin", "main", cwd=stale_tick, check=True)
        ceo_scale.scale_moves(stale_tick, ref)
        self.assertEqual(
            ceo.read_json(stale_tick / ".ceo" / "scale.json"),
            {"merge": removed_merge, "lines": 4, "limit": ceo_scale.DEFAULT_LIMIT},
        )
        self.assertEqual(self.slim_orders(stale_tick, ref), orders)

    def test_tracked_symlink_ceo_toml_uses_linked_limit(self):
        local = self.tmp / "local-linked"
        local.mkdir()
        ceo.git("init", "-q", "-b", "main", cwd=local, check=True)
        for key, value in (("gc.auto", "0"), ("maintenance.auto", "false")):
            ceo.git("config", key, value, cwd=local, check=True)
        (local / "config").mkdir()
        (local / "config" / "project.toml").write_text("code_limit = 2\n")
        (local / "ceo.toml").symlink_to("config/project.toml")
        (local / ".gitignore").write_text(".ceo/\n")
        (local / "app.py").write_text("x = 1\n")
        ceo.git("add", ".", cwd=local, check=True)
        ceo.git("commit", "-qm", "seed project and shared config", cwd=local, check=True)
        self.merge_changes(local, {"app.py": "x = 1\n" * 3}, "grow app to three lines")
        self.assertEqual(ceo.git("status", "--porcelain", cwd=local, check=True).stdout.strip(), "")

        self.assertEqual(ceo_scale.reading(local), {"lines": 3, "limit": 2})
        ceo_scale.scale_moves(local, "refs/heads/main")
        saved = ceo.read_json(local / ".ceo" / "scale.json")
        self.assertEqual(saved.get("limit"), 2, saved)
        self.assertEqual(self.slim_orders(local, "main"), ["orders/001-slim-code.md"])

    def test_symlink_chain_directory_link_and_stale_checkout_weigh_snapshot_target(self):
        ref = "refs/remotes/origin/main"
        ceo.git("rm", "-q", "ceo.toml", cwd=self.repo, check=True)
        (self.repo / "configs" / "prod").mkdir(parents=True)
        (self.repo / "configs" / "prod" / "project.toml").write_text("code_limit = 5\n")
        (self.repo / "dir_link").symlink_to("configs/prod")
        (self.repo / "links").mkdir()
        (self.repo / "links" / "active.toml").symlink_to("../dir_link/project.toml")
        (self.repo / "ceo.toml").symlink_to("./links/active.toml")
        (self.repo / "app.py").write_text("x = 1\n")
        self.commit_all("seed chained symlink config")

        tick = self.clone_tick("tick-linked-chain")
        # Newer merge lowers the linked config's code_limit from 5 to 3 while tick's checkout stays at 5.
        newer = self.merge_changes(
            self.repo,
            {"configs/prod/project.toml": "code_limit = 3\n", "app.py": "x = 1\n" * 4},
            "lower linked code_limit to 3",
        )
        ceo.git("fetch", "-q", "origin", "main", cwd=tick, check=True)
        self.assertEqual(ceo_scale.reading(tick), {"lines": 1, "limit": 5})
        ceo_scale.scale_moves(tick, ref)
        self.assertEqual(ceo.read_json(tick / ".ceo" / "scale.json"), {"merge": newer, "lines": 4, "limit": 3})
        orders = self.slim_orders(tick, ref)
        self.assertEqual(len(orders), 1, orders)
        order_text = ceo.git("show", f"{ref}:{orders[0]}", cwd=tick, check=True).stdout
        self.assertIn("reached 4 lines (1 over `code_limit` of 3)", order_text)

        # When the linked tracked file leaves code_limit unset in both ref and HEAD, editing it locally applies.
        ceo.git("pull", "-q", "--ff-only", "origin", "main", cwd=self.repo, check=True)
        (self.repo / orders[0]).with_suffix(".cut").write_text("Cut.\n")
        self.commit_all("cut chained slimming order")
        self.merge_changes(
            self.repo,
            {"configs/prod/project.toml": 'name = "app"\n', "app.py": "x = 1\n" * 2},
            "unset code_limit in linked config",
        )
        tick2 = self.clone_tick("tick-linked-local")
        (tick2 / "configs" / "prod" / "project.toml").write_text('name = "app"\ncode_limit = 2\n')
        grown = self.merge_changes(self.repo, {"app.py": "x = 1\n" * 3}, "grow over working linked limit")
        ceo.git("fetch", "-q", "origin", "main", cwd=tick2, check=True)
        ceo_scale.scale_moves(tick2, ref)
        self.assertEqual(ceo.read_json(tick2 / ".ceo" / "scale.json"), {"merge": grown, "lines": 3, "limit": 2})
        self.assertEqual(len(self.slim_orders(tick2, ref)), 2)

    def test_invalid_or_escaping_tracked_symlinks_return_empty_tree_settings(self):
        outside = self.tmp / "outside.toml"
        outside.write_text("code_limit = 2\n")
        (self.repo / "config").mkdir()
        (self.repo / "config" / "project.toml").write_text("code_limit = 2\n")

        cases = [
            ("dangling", "config/missing.toml"),
            ("escaping-relative", "../outside.toml"),
            ("escaping-absolute", str(outside)),
            ("directory", "config"),
            ("trailing-slash", "config/project.toml/"),
            ("trailing-dot", "config/project.toml/."),
            ("self-loop", "ceo.toml"),
        ]
        for label, target in cases:
            with self.subTest(label=label):
                link = self.repo / "ceo.toml"
                if link.exists() or link.is_symlink():
                    link.unlink()
                os.symlink(target, link)
                self.commit_all(f"symlink {label}")
                self.assertIsNone(ceo_scale.tree_blob(self.repo, "HEAD", "ceo.toml"))
                self.assertEqual(ceo_scale.tree_settings(self.repo, "HEAD"), {})

    def test_absolute_symlink_to_tracked_config_uses_snapshot_limit(self):
        local = self.init_repo("local-abs-link")
        (local / ".gitignore").write_text(".ceo/\n")
        (local / "config").mkdir()
        tracked = local / "config" / "project.toml"
        tracked.write_text("code_limit = 2\n")
        (local / "ceo.toml").symlink_to(tracked)
        (local / "app.py").write_text("x = 1\n")
        ceo.git("add", ".", cwd=local, check=True)
        ceo.git("commit", "-qm", "seed project with tracked absolute symlink", cwd=local, check=True)
        self.merge_changes(local, {"app.py": "x = 1\n" * 3}, "grow app to three lines")

        tracked.write_text("code_limit = 4\n")
        ceo_scale.scale_moves(local, "refs/heads/main")
        saved = ceo.read_json(local / ".ceo" / "scale.json")
        self.assertEqual(saved.get("limit"), 2, saved)
        self.assertEqual(self.slim_orders(local, "main"), ["orders/001-slim-code.md"])

    def test_absolute_symlink_chain_alias_reentry_and_invalid_absolute_targets(self):
        local = self.init_repo("local-abs-chain")
        alias = self.tmp / "repo-alias"
        alias.symlink_to(local)
        (local / ".gitignore").write_text(".ceo/\n")
        (local / "configs" / "prod").mkdir(parents=True)
        (local / "configs" / "prod" / "project.toml").write_text("code_limit = 5\n")
        (local / "links").mkdir()
        (local / "links" / "active.toml").symlink_to(alias / "dir_link" / "project.toml")
        (local / "dir_link").symlink_to(local / "configs" / "prod")
        (local / "ceo.toml").symlink_to("links/active.toml")
        (local / "app.py").write_text("x = 1\n")
        ceo.git("add", ".", cwd=local, check=True)
        ceo.git("commit", "-qm", "seed chained absolute symlink via alias", cwd=local, check=True)

        # Lower limit in a branch commit while leaving the working tree on an older limit.
        self.merge_changes(
            local,
            {"configs/prod/project.toml": "code_limit = 3\n", "app.py": "x = 1\n" * 4},
            "lower linked limit to 3",
        )
        (local / "configs" / "prod" / "project.toml").write_text("code_limit = 9\n")
        ceo_scale.scale_moves(local, "refs/heads/main")
        saved = ceo.read_json(local / ".ceo" / "scale.json")
        self.assertEqual(saved.get("limit"), 3, saved)
        self.assertEqual(self.slim_orders(local, "main"), ["orders/001-slim-code.md"])

        # Relative symlink stepping out and back into the checkout resolves in the snapshot too.
        (local / "configs" / "prod" / "project.toml").write_text("code_limit = 3\n")
        (local / "ceo.toml").unlink()
        (local / "ceo.toml").symlink_to(f"../{local.name}/configs/prod/project.toml")
        ceo.git("add", "ceo.toml", cwd=local, check=True)
        ceo.git("commit", "-qm", "re-entering relative symlink", cwd=local, check=True)
        self.assertEqual(ceo_scale.tree_settings(local, "HEAD"), {"code_limit": 3})

        # Invalid or escaping absolute symlinks inside the checkout return None / {}.
        outside = self.tmp / "outside-abs.toml"
        outside.write_text("code_limit = 2\n")
        bad_cases = [
            ("abs-dangling", str(local / "configs" / "missing.toml")),
            ("abs-directory", str(local / "configs" / "prod")),
            ("abs-trailing-slash", f"{local / 'configs' / 'prod' / 'project.toml'}/"),
            ("abs-self-loop", str(local / "ceo.toml")),
            ("abs-escape-dotdot", f"{local}/../{outside.name}"),
        ]
        for label, target in bad_cases:
            with self.subTest(label=label):
                link = local / "ceo.toml"
                link.unlink()
                os.symlink(target, link)
                ceo.git("add", "ceo.toml", cwd=local, check=True)
                ceo.git("commit", "-qm", f"bad {label}", cwd=local, check=True)
                self.assertIsNone(ceo_scale.tree_blob(local, "HEAD", "ceo.toml"))
                self.assertEqual(ceo_scale.tree_settings(local, "HEAD"), {})

    def test_stale_unreadable_head_config_does_not_block_valid_fetched_merge(self):
        origin = self.init_repo("stale-origin.git", bare=True)
        writer = self.init_repo("stale-writer")
        ceo.git("remote", "add", "origin", str(origin), cwd=writer, check=True)
        (writer / ".gitignore").write_text(".ceo/\n")
        (writer / "ceo.toml").write_text('name = "app\n')
        (writer / "app.py").write_text("x = 1\n")
        ceo.git("add", ".", cwd=writer, check=True)
        ceo.git("commit", "-qm", "seed broken config", cwd=writer, check=True)
        ceo.git("push", "-q", "origin", "main", cwd=writer, check=True)

        tick = self.tmp / "stale-tick"
        ceo.git("clone", "-q", str(origin), str(tick), cwd=self.tmp, check=True)
        for key, value in (("gc.auto", "0"), ("maintenance.auto", "false")):
            ceo.git("config", key, value, cwd=tick, check=True)
        (tick / "ceo.toml").write_text('name = "app"\n')

        self.merge_changes(
            writer,
            {"ceo.toml": 'name = "app"\ncode_limit = 2\n', "app.py": "x = 1\n" * 3},
            "set valid config and three lines",
        )
        ceo.git("fetch", "-q", "origin", "main", cwd=tick, check=True)
        ceo_scale.scale_moves(tick, "refs/remotes/origin/main")
        saved = ceo.read_json(tick / ".ceo" / "scale.json")
        self.assertEqual(saved.get("limit"), 2, saved)
        self.assertEqual(self.slim_orders(tick, "origin/main"), ["orders/001-slim-code.md"])

    def test_stale_unreadable_head_with_broken_or_overriding_working_config(self):
        # Subcase A: both stale HEAD and unmodified working ceo.toml are unreadable; fetched merge is valid.
        origin_a = self.init_repo("stale-a-origin.git", bare=True)
        writer_a = self.init_repo("stale-a-writer")
        ceo.git("remote", "add", "origin", str(origin_a), cwd=writer_a, check=True)
        (writer_a / ".gitignore").write_text(".ceo/\n")
        (writer_a / "ceo.toml").write_text('name = "app\n')
        (writer_a / "app.py").write_text("x = 1\n")
        ceo.git("add", ".", cwd=writer_a, check=True)
        ceo.git("commit", "-qm", "seed broken config", cwd=writer_a, check=True)
        ceo.git("push", "-q", "origin", "main", cwd=writer_a, check=True)

        tick_a = self.tmp / "stale-a-tick"
        ceo.git("clone", "-q", str(origin_a), str(tick_a), cwd=self.tmp, check=True)
        for key, value in (("gc.auto", "0"), ("maintenance.auto", "false")):
            ceo.git("config", key, value, cwd=tick_a, check=True)

        # Control: weighing the broken commit itself still refuses and saves nothing.
        with self.assertRaises(ceo.Refused):
            ceo_scale.snapshot_settings(tick_a, "refs/remotes/origin/main")

        self.merge_changes(
            writer_a,
            {"ceo.toml": 'name = "app"\ncode_limit = 2\n', "app.py": "x = 1\n" * 3},
            "fix config and grow app",
        )
        ceo.git("fetch", "-q", "origin", "main", cwd=tick_a, check=True)
        ceo_scale.scale_moves(tick_a, "refs/remotes/origin/main")
        self.assertEqual(ceo.read_json(tick_a / ".ceo" / "scale.json").get("limit"), 2)
        self.assertEqual(self.slim_orders(tick_a, "origin/main"), ["orders/001-slim-code.md"])

        # Subcase B: stale HEAD is unreadable while working ceo.toml sets code_limit_serves;
        # HEAD cannot be proven to leave code_limit_serves unset, so working value is ignored and fetched merge is weighed.
        origin_b = self.init_repo("stale-b-origin.git", bare=True)
        writer_b = self.init_repo("stale-b-writer")
        ceo.git("remote", "add", "origin", str(origin_b), cwd=writer_b, check=True)
        (writer_b / ".gitignore").write_text(".ceo/\n")
        (writer_b / "ceo.toml").write_text('name = "app\n')
        (writer_b / "app.py").write_text("x = 1\n")
        ceo.git("add", ".", cwd=writer_b, check=True)
        ceo.git("commit", "-qm", "seed broken config", cwd=writer_b, check=True)
        ceo.git("push", "-q", "origin", "main", cwd=writer_b, check=True)

        tick_b = self.tmp / "stale-b-tick"
        ceo.git("clone", "-q", str(origin_b), str(tick_b), cwd=self.tmp, check=True)
        for key, value in (("gc.auto", "0"), ("maintenance.auto", "false")):
            ceo.git("config", key, value, cwd=tick_b, check=True)
        (tick_b / "ceo.toml").write_text('name = "app"\ncode_limit_serves = "intents/missing.md #m1 part"\n')

        self.merge_changes(
            writer_b,
            {"ceo.toml": 'name = "app"\ncode_limit = 2\n', "app.py": "x = 1\n" * 3},
            "fix config and grow app",
        )
        ceo.git("fetch", "-q", "origin", "main", cwd=tick_b, check=True)
        ceo_scale.scale_moves(tick_b, "refs/remotes/origin/main")
        self.assertEqual(ceo.read_json(tick_b / ".ceo" / "scale.json").get("limit"), 2)
        orders_b = self.slim_orders(tick_b, "origin/main")
        self.assertEqual(orders_b, ["orders/001-slim-code.md"])
        self.assertIn("Serves: on top", ceo.git("show", f"origin/main:{orders_b[0]}", cwd=tick_b, check=True).stdout)

    def test_branch_switch_between_head_and_disk_read_does_not_record_other_branch_limit(self):
        local = self.init_repo("head-race")
        ref = "refs/heads/main"
        (local / ".gitignore").write_text(".ceo/\n")
        (local / "ceo.toml").write_text('name = "app"\n')
        (local / "app.py").write_text("#\n")
        ceo.git("add", ".", cwd=local, check=True)
        ceo.git("commit", "-qm", "seed project without limit", cwd=local, check=True)
        weighed = self.merge_changes(local, {"app.py": "#\n" * 6701}, "grow past default limit")

        ceo.git("switch", "-qc", "other", cwd=local, check=True)
        (local / "ceo.toml").write_text('name = "app"\ncode_limit = 9000\n')
        ceo.git("commit", "-qam", "set other branch limit", cwd=local, check=True)
        ceo.git("switch", "-q", "main", cwd=local, check=True)

        real_rev, switched = ceo_scale.rev, False

        def switch_after_head_read(project, name):
            nonlocal switched
            found = real_rev(project, name)
            if name == "HEAD" and not switched:
                switched = True
                ceo.git("switch", "-q", "other", cwd=project, check=True)
            return found

        with patch.object(ceo_scale, "rev", switch_after_head_read):
            ceo_scale.scale_moves(local, ref)
        ceo_scale.scale_moves(local, ref)
        self.assertEqual(ceo.read_json(local / ".ceo" / "scale.json"), {"merge": weighed, "lines": 6701, "limit": 6700})
        self.assertEqual(self.slim_orders(local, "main"), ["orders/001-slim-code.md"])

    def test_head_race_during_disk_read_persistent_race_and_reverse_switch(self):
        # Subcase A: switch happens during settings() read on a symlinked ceo.toml.
        local_a = self.init_repo("head-race-settings")
        ref = "refs/heads/main"
        (local_a / ".gitignore").write_text(".ceo/\n")
        (local_a / "config").mkdir()
        (local_a / "config" / "project.toml").write_text('name = "app"\n')
        (local_a / "ceo.toml").symlink_to("config/project.toml")
        (local_a / "app.py").write_text("#\n")
        ceo.git("add", ".", cwd=local_a, check=True)
        ceo.git("commit", "-qm", "seed symlinked config without limit", cwd=local_a, check=True)
        weighed_a = self.merge_changes(local_a, {"app.py": "#\n" * 6701}, "grow past default limit")

        ceo.git("switch", "-qc", "other", cwd=local_a, check=True)
        (local_a / "config" / "project.toml").write_text('name = "app"\ncode_limit = 9000\n')
        ceo.git("commit", "-qam", "set other branch linked limit", cwd=local_a, check=True)
        ceo.git("switch", "-q", "main", cwd=local_a, check=True)

        real_settings, switched_a = ceo_scale.settings, False

        def switch_during_disk_read(project, name="ceo.toml"):
            nonlocal switched_a
            if not switched_a:
                switched_a = True
                ceo.git("switch", "-q", "other", cwd=project, check=True)
            return real_settings(project, name)

        with patch.object(ceo_scale, "settings", switch_during_disk_read):
            ceo_scale.scale_moves(local_a, ref)
        self.assertEqual(ceo.read_json(local_a / ".ceo" / "scale.json"), {"merge": weighed_a, "lines": 6701, "limit": 6700})
        self.assertEqual(self.slim_orders(local_a, "main"), ["orders/001-slim-code.md"])

        # Subcase B: persistent HEAD movement refuses without writing stale scale.json, so the next tick succeeds.
        local_b = self.init_repo("head-race-persistent")
        (local_b / ".gitignore").write_text(".ceo/\n")
        (local_b / "ceo.toml").write_text('name = "app"\n')
        (local_b / "app.py").write_text("#\n")
        ceo.git("add", ".", cwd=local_b, check=True)
        ceo.git("commit", "-qm", "seed without limit", cwd=local_b, check=True)
        weighed_b = self.merge_changes(local_b, {"app.py": "#\n" * 6701}, "grow past default limit")
        ceo.git("switch", "-qc", "other", cwd=local_b, check=True)
        (local_b / "ceo.toml").write_text('name = "app"\ncode_limit = 9000\n')
        ceo.git("commit", "-qam", "other branch limit", cwd=local_b, check=True)
        ceo.git("switch", "-q", "main", cwd=local_b, check=True)

        real_rev, toggle = ceo_scale.rev, ["other"]

        def flip_every_head_read(project, name):
            found = real_rev(project, name)
            if name == "HEAD":
                target = toggle[0]
                toggle[0] = "main" if target == "other" else "other"
                ceo.git("switch", "-q", target, cwd=project, check=True)
            return found

        with patch.object(ceo_scale, "rev", flip_every_head_read):
            ceo_scale.scale_moves(local_b, ref)
        self.assertFalse((local_b / ".ceo" / "scale.json").exists())
        self.assertEqual(self.slim_orders(local_b, "main"), [])

        ceo_scale.scale_moves(local_b, ref)
        self.assertEqual(ceo.read_json(local_b / ".ceo" / "scale.json"), {"merge": weighed_b, "lines": 6701, "limit": 6700})
        self.assertEqual(self.slim_orders(local_b, "main"), ["orders/001-slim-code.md"])

        # Subcase C: reverse switch from other (committed 9000) to main (unset, working 2) honors working 2.
        local_c = self.init_repo("head-race-reverse")
        (local_c / ".gitignore").write_text(".ceo/\n")
        (local_c / "ceo.toml").write_text('name = "app"\n')
        (local_c / "app.py").write_text("x = 1\n")
        ceo.git("add", ".", cwd=local_c, check=True)
        ceo.git("commit", "-qm", "seed without limit", cwd=local_c, check=True)
        weighed_c = self.merge_changes(local_c, {"app.py": "x = 1\n" * 3}, "grow to three lines")
        ceo.git("switch", "-qc", "other", cwd=local_c, check=True)
        (local_c / "ceo.toml").write_text('name = "app"\ncode_limit = 9000\n')
        ceo.git("commit", "-qam", "other branch limit", cwd=local_c, check=True)

        switched_c = False

        def switch_to_main_with_local_limit(project, name):
            nonlocal switched_c
            found = real_rev(project, name)
            if name == "HEAD" and not switched_c:
                switched_c = True
                ceo.git("switch", "-q", "main", cwd=project, check=True)
                (project / "ceo.toml").write_text('name = "app"\ncode_limit = 2\n')
            return found

        with patch.object(ceo_scale, "rev", switch_to_main_with_local_limit):
            ceo_scale.scale_moves(local_c, ref)
        self.assertEqual(ceo.read_json(local_c / ".ceo" / "scale.json"), {"merge": weighed_c, "lines": 3, "limit": 2})
        self.assertEqual(self.slim_orders(local_c, "main"), ["orders/001-slim-code.md"])


if __name__ == "__main__":
    unittest.main()
