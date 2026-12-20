"""Code line scale hold-back: finished slimming floor, declared cleanup steps, and survival across dips under limit."""
import unittest
from pathlib import Path

import ceo
import ceo_scale
from test_door import DoorCase


class ScaleHold(DoorCase):
    def merge_files(self, repo, files, message, branch="piece", push=True):
        """Commit files on branch, merge --no-ff into main, push when origin exists, and return HEAD."""
        ceo.git("switch", "-qc", branch, cwd=repo, check=True)
        for rel, content in files.items():
            target = repo / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if content is None:
                target.unlink(missing_ok=True)
                ceo.git("rm", "-qf", "--", rel, cwd=repo, check=True)
            else:
                target.write_text(content, encoding="utf-8")
                ceo.git("add", "--", rel, cwd=repo, check=True)
        ceo.git("commit", "-qm", message, cwd=repo, check=True)
        ceo.git("switch", "-q", "main", cwd=repo, check=True)
        ceo.git("merge", "-q", "--no-ff", "-m", message, branch, cwd=repo, check=True)
        ceo.git("branch", "-D", branch, cwd=repo, check=True)
        if push and ceo.git("remote", cwd=repo, check=True).stdout.strip():
            ceo.git("push", "-q", "origin", "main", cwd=repo, check=True)
        return ceo.git("rev-parse", "HEAD", cwd=repo, check=True).stdout.strip()

    def init_local(self, name, limit=20):
        repo = self.tmp / name
        repo.mkdir()
        ceo.git("init", "-q", "-b", "main", "--template=", cwd=repo, check=True)
        for key, value in (("gc.auto", "0"), ("maintenance.auto", "false")):
            ceo.git("config", key, value, cwd=repo, check=True)
        (repo / ".gitignore").write_text(".ceo/\n", encoding="utf-8")
        (repo / "ceo.toml").write_text(f"code_limit = {limit}\n", encoding="utf-8")
        ceo.git("add", "--", ".gitignore", "ceo.toml", cwd=repo, check=True)
        ceo.git("commit", "-qm", "seed limit", cwd=repo, check=True)
        return repo

    def commit_files(self, repo, files, message):
        for rel, content in files.items():
            target = repo / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            ceo.git("add", "--", rel, cwd=repo, check=True)
        ceo.git("commit", "-qm", message, cwd=repo, check=True)

    def slim_orders(self, repo, ref="main"):
        listed = ceo.git("ls-tree", "-r", "--name-only", ref, "orders", cwd=repo, check=True).stdout.splitlines()
        return sorted(p for p in listed if p.endswith("-slim-code.md"))

    def record_merge(self, repo, order_path, merged_sha, swept=False, by_hand=False):
        slug = ceo.slugify(Path(order_path).stem)
        if by_hand:
            folder = repo / ".ceo" / "landed-by-hand"
            folder.mkdir(parents=True, exist_ok=True)
            (folder / slug).write_text(f"{merged_sha} landed by hand\n", encoding="utf-8")
            return
        if swept:
            folder = repo / ".ceo" / "swept"
            folder.mkdir(parents=True, exist_ok=True)
            ceo.write_json(folder / slug, {"merged": merged_sha})
            return
        receipt = repo / ".ceo" / "runs" / slug / "result.json"
        receipt.parent.mkdir(parents=True, exist_ok=True)
        ceo.write_json(receipt, {"state": "done", "order": order_path, "merged": merged_sha})

    def weigh(self, repo, tip, lines, limit=20, ref="refs/heads/main"):
        ceo_scale.scale_moves(repo, ref)
        self.assertEqual(ceo.read_json(repo / ".ceo" / "scale.json"), {"merge": tip, "lines": lines, "limit": limit})
        return self.slim_orders(repo, ref)

    def slim_round(self, num, root, extra_goal="", serves="on top"):
        return (
            f"# Remove duplicated code\n\nServes: {serves}\n\nORDER: {num}\nROUND: 1\nREPLACES: {root}\n\n"
            f"## Goal\nRemove duplication.{extra_goal}\n\n## Done when\n```bash\ntrue\n```\n\n"
            "## Not asked\nChanging the limit.\n"
        )

    def test_cleanup_steps_parser_formats_and_exclusions(self):
        order = (
            "# Slim code\n\n"
            "Serves: intents/standing.md #s1 part\n"
            "Cleanup: intents/header.md #h1\n\n"
            "## Goal\n"
            "Belongs to intents/a.md #z1, also intents/b.md (#z2, #z3) and `intents/c.md`'s `#c1`.\n"
            "And #r1 of intents/d.md plus `#r2` in `intents/e.md`, and #r3 of intents/f.md.\n"
            "```bash\n"
            "# intents/fenced.md #f1\n"
            "```\n"
            "Bad refs: other/intents/bad.md #b1, intents/bad.md.bak #b2, intents/bad.md/x #b3, intents/bad.md #123.\n\n"
            "## Done when\n```bash\n# intents/done.md #d1\ntrue\n```\n\n"
            "## Not asked\nRunning intents/not-asked.md #n1.\n"
        )
        self.assertEqual(
            ceo_scale.cleanup_steps(order),
            [
                ("intents/header.md", "h1"),
                ("intents/a.md", "z1"),
                ("intents/b.md", "z2"),
                ("intents/b.md", "z3"),
                ("intents/c.md", "c1"),
                ("intents/d.md", "r1"),
                ("intents/e.md", "r2"),
                ("intents/f.md", "r3"),
            ],
        )

    def test_floor_holds_through_regrowth_updates_on_newer_family_and_survives_dip(self):
        repo = self.init_local("floor", limit=20)
        first = self.merge_files(repo, {"app.py": "x=1\n" * 30}, "initial growth", "grow1")
        self.assertEqual(self.weigh(repo, first, 30), ["orders/001-slim-code.md"])

        round1 = "orders/001-round-1.md"
        self.commit_files(repo, {round1: self.slim_round("001", "orders/001-slim-code.md")}, "file round 1")
        landed1 = self.merge_files(repo, {"app.py": "x=1\n" * 25}, "slim to 25", "r1")
        self.record_merge(repo, round1, landed1)

        # Hold at 25, docs-only 25, reduction to 24, and regrowth back to 25.
        self.assertEqual(self.weigh(repo, landed1, 25), ["orders/001-slim-code.md"])
        for label, files, count in (
            ("docs", {"README.md": "hi\n"}, 25),
            ("drop24", {"app.py": "x=1\n" * 24}, 24),
            ("regrow25", {"app.py": "x=1\n" * 25}, 25),
        ):
            tip = self.merge_files(repo, files, label, label)
            self.assertEqual(self.weigh(repo, tip, count), ["orders/001-slim-code.md"], label)

        # Growth past 25 files a second slimming order targeting the original limit (20).
        grow26 = self.merge_files(repo, {"app.py": "x=1\n" * 26}, "grow to 26", "grow26")
        slims = self.weigh(repo, grow26, 26)
        self.assertEqual(slims, ["orders/001-slim-code.md", "orders/002-slim-code.md"])
        self.assertIn("at most 20 lines", ceo.git("show", "main:orders/002-slim-code.md", cwd=repo, check=True).stdout)

        # Second slimming family lowers the floor to 22; regrowth to 23 (< 25, > 22) files a third order.
        round2 = "orders/002-round-1.md"
        self.commit_files(repo, {round2: self.slim_round("002", "orders/002-slim-code.md")}, "file round 2")
        landed2 = self.merge_files(repo, {"app.py": "x=1\n" * 22}, "slim to 22", "r2")
        self.record_merge(repo, round2, landed2)
        self.assertEqual(self.weigh(repo, landed2, 22), slims)
        grow23 = self.merge_files(repo, {"app.py": "x=1\n" * 23}, "grow to 23", "grow23")
        slims3 = self.weigh(repo, grow23, 23)
        self.assertEqual(slims3, [*slims, "orders/003-slim-code.md"])

        # Third slimming family lands at 24; dipping under limit (19 <= 20) still waits until main exceeds 24.
        round3 = "orders/003-round-1.md"
        self.commit_files(repo, {round3: self.slim_round("003", "orders/003-slim-code.md")}, "file round 3")
        landed3 = self.merge_files(repo, {"app.py": "x=1\n" * 24}, "slim to 24", "r3")
        self.record_merge(repo, round3, landed3)
        self.assertEqual(self.weigh(repo, landed3, 24), slims3)

        for label, count in (("dip19", 19), ("cross21", 21), ("back24", 24)):
            tip = self.merge_files(repo, {"app.py": "x=1\n" * count}, label, label)
            self.assertEqual(self.weigh(repo, tip, count), slims3, label)
        past25 = self.merge_files(repo, {"app.py": "x=1\n" * 25}, "exceed 24", "past25")
        self.assertEqual(self.weigh(repo, past25, 25), [*slims3, "orders/004-slim-code.md"])

    def test_floor_survives_dips_to_limit_zero_and_cleanup_release_until_exceeded(self):
        # Dips to exact limit, zero lines, and unweighed dips still hold back up to reached count; a later
        # slimming family that actually lands under limit clears the older over-limit floor.
        origin = self.tmp / "dip-origin.git"
        ceo.git("init", "-q", "--bare", "-b", "main", "--template=", str(origin), cwd=self.tmp, check=True)
        repo = self.init_local("dip-work", limit=20)
        ceo.git("remote", "add", "origin", str(origin), cwd=repo, check=True)
        ceo.git("push", "-q", "origin", "main", cwd=repo, check=True)
        ref = "refs/remotes/origin/main"

        def weigh_origin(tip, lines):
            ceo_scale.scale_moves(repo, ref)
            self.assertEqual(ceo.read_json(repo / ".ceo" / "scale.json"), {"merge": tip, "lines": lines, "limit": 20})
            return self.slim_orders(origin, "main")

        first = self.merge_files(repo, {"app.py": "x=1\n" * 30}, "over limit", "over")
        self.assertEqual(weigh_origin(first, 30), ["orders/001-slim-code.md"])
        self.commit_files(repo, {"orders/001-round-1.md": self.slim_round("001", "orders/001-slim-code.md")}, "round 1")
        ceo.git("push", "-q", "origin", "main", cwd=repo, check=True)
        landed = self.merge_files(repo, {"app.py": "x=1\n" * 25}, "land at 25", "land25")
        self.record_merge(repo, "orders/001-round-1.md", landed)
        self.assertEqual(weigh_origin(landed, 25), ["orders/001-slim-code.md"])

        # Drop to exact limit (20), regrow to 21, drop to zero lines, then unweighed dip (18) + rebound to 25.
        for label, files, count in (
            ("at-limit", {"app.py": "x=1\n" * 20}, 20),
            ("regrow-21", {"app.py": "x=1\n" * 21}, 21),
            ("remove-py", {"app.py": None}, 0),
        ):
            tip = self.merge_files(repo, files, label, label)
            self.assertEqual(weigh_origin(tip, count), ["orders/001-slim-code.md"], label)
        self.merge_files(repo, {"app.py": "x=1\n" * 18}, "unweighed dip", "dip18")
        rebound = self.merge_files(repo, {"app.py": "x=1\n" * 25}, "rebound to floor", "rebound25")
        self.assertEqual(weigh_origin(rebound, 25), ["orders/001-slim-code.md"])

        # Only exceeding 25 files a new slimming order; once that family lands under limit (19), 21 files again.
        past = self.merge_files(repo, {"app.py": "x=1\n" * 26}, "exceed 25", "past26")
        self.assertEqual(weigh_origin(past, 26), ["orders/001-slim-code.md", "orders/002-slim-code.md"])
        under = self.merge_files(repo, {"app.py": "x=1\n" * 19}, "slim under limit", "under19")
        self.record_merge(repo, "orders/002-slim-code.md", under)
        self.assertEqual(weigh_origin(under, 19), ["orders/001-slim-code.md", "orders/002-slim-code.md"])
        over_again = self.merge_files(repo, {"app.py": "x=1\n" * 21}, "over after clean slim", "over21")
        self.assertEqual(weigh_origin(over_again, 21),
                         ["orders/001-slim-code.md", "orders/002-slim-code.md", "orders/003-slim-code.md"])

        # A cleanup step finishing while dropping under limit (18 <= 20) still keeps the landed floor (25).
        r_clean = self.init_local("cleanup-dip-floor", limit=20)
        self.commit_files(r_clean, {
            "intents/clean.md": "# Clean\n\n## Map\n\n### Sweep\n- plans/s.md — s.\n  - Sweep old paths #z1\n",
        }, "add intent")
        self.assertEqual(
            self.weigh(r_clean, self.merge_files(r_clean, {"app.py": "x=1\n" * 30}, "over", "over"), 30),
            ["orders/001-slim-code.md"],
        )
        self.commit_files(r_clean, {
            "orders/001-round-1.md": self.slim_round("001", "orders/001-slim-code.md", " Remaining work is intents/clean.md #z1."),
        }, "file round 1")
        land_c = self.merge_files(r_clean, {"app.py": "x=1\n" * 25}, "land at 25", "landc")
        self.record_merge(r_clean, "orders/001-round-1.md", land_c)
        self.assertEqual(self.weigh(r_clean, land_c, 25), ["orders/001-slim-code.md"])
        fin = "orders/010-finish.md"
        self.commit_files(r_clean, {
            fin: "# Finish\n\nServes: intents/clean.md #z1 finishes\n\n## Goal\nFinish.\n\n## Done when\n```bash\ntrue\n```\n\n## Not asked\nNone.\n",
        }, "file finish order")
        drop_fin = self.merge_files(r_clean, {"app.py": "x=1\n" * 18}, "finish cleanup under limit", "dropfin")
        self.record_merge(r_clean, fin, drop_fin)
        self.assertEqual(self.weigh(r_clean, drop_fin, 18), ["orders/001-slim-code.md"])
        for label, count in (("regrow22", 22), ("regrow25", 25)):
            tip = self.merge_files(r_clean, {"app.py": "x=1\n" * count}, label, label)
            self.assertEqual(self.weigh(r_clean, tip, count), ["orders/001-slim-code.md"], label)
        exceed_c = self.merge_files(r_clean, {"app.py": "x=1\n" * 26}, "exceed 25 after cleanup", "exceedc")
        self.assertEqual(self.weigh(r_clean, exceed_c, 26), ["orders/001-slim-code.md", "orders/011-slim-code.md"])

    def test_declared_cleanup_holds_growth_and_releases_when_finished_dropped_or_closed(self):
        intent_text = (
            "# Cleanup\n\n## Map\n\n### Sweep\n"
            "- plans/sweep.md — Remove old paths.\n"
            "  - Remove old ask paths #z1\n"
            "  - Standing budget #k1\n"
        )
        # Case A: finishes order releases #z1; part and cut/unmerged finishes orders do not.
        repo = self.init_local("cleanup-finish", limit=20)
        self.commit_files(repo, {
            "intents/clean.md": intent_text,
            "ceo.toml": 'code_limit = 20\ncode_limit_serves = "intents/clean.md #k1 part"\n',
        }, "add intent and serves")
        first = self.merge_files(repo, {"app.py": "x=1\n" * 30}, "over limit", "grow")
        self.assertEqual(self.weigh(repo, first, 30), ["orders/001-slim-code.md"])

        round1 = "orders/001-round-1.md"
        self.commit_files(repo, {
            round1: self.slim_round(
                "001", "orders/001-slim-code.md",
                " The rest comes off in\nintents/clean.md (#z1).",
                serves="intents/clean.md #k1 part",
            ),
        }, "file round 1 with cleanup #z1")
        landed = self.merge_files(repo, {"app.py": "x=1\n" * 25}, "land round 1", "r1")
        self.record_merge(repo, round1, landed)
        self.assertEqual(self.weigh(repo, landed, 25), ["orders/001-slim-code.md"])

        # Growth past 25 and past 30 holds while #z1 is open.
        g32 = self.merge_files(repo, {"app.py": "x=1\n" * 32}, "grow during cleanup", "g32")
        self.assertEqual(self.weigh(repo, g32, 32), ["orders/001-slim-code.md"])

        # A merged 'part' order does not close #z1.
        part_order = "orders/010-part.md"
        self.commit_files(repo, {
            part_order: "# Part\n\nServes: intents/clean.md #z1 part\n\n## Goal\nPart.\n\n## Done when\n```bash\ntrue\n```\n\n## Not asked\nNone.\n",
        }, "file part order")
        m_part = self.merge_files(repo, {"app.py": "x=1\n" * 33}, "merge part", "mpart")
        self.record_merge(repo, part_order, m_part)
        self.assertEqual(self.weigh(repo, m_part, 33), ["orders/001-slim-code.md"])

        # An unmerged or cut 'finishes' order does not close #z1.
        fin_order = "orders/011-finish.md"
        self.commit_files(repo, {
            fin_order: "# Finish\n\nServes: intents/clean.md #z1 finishes\n\n## Goal\nFinish.\n\n## Done when\n```bash\ntrue\n```\n\n## Not asked\nNone.\n",
            "orders/011-finish.cut": "Replaced.\n",
        }, "file cut finish order")
        m_cut = self.merge_files(repo, {"app.py": "x=1\n" * 34}, "merge while cut", "mcut")
        self.assertEqual(self.weigh(repo, m_cut, 34), ["orders/001-slim-code.md"])

        # A merged replacement round of the finishes order closes #z1; since 28 > 25, scale files a new order
        # (proving Serves: #k1 part from the header did NOT act as a cleanup step).
        fin_r2 = "orders/011-round-2.md"
        self.commit_files(repo, {
            fin_r2: f"# Finish r2\n\nORDER: 011\nROUND: 2\nREPLACES: {fin_order}\n\n## Goal\nFinish.\n\n## Done when\n```bash\ntrue\n```\n\n## Not asked\nNone.\n",
        }, "file finish round 2")
        m_fin = self.merge_files(repo, {"app.py": "x=1\n" * 28}, "finish z1", "mfin")
        self.record_merge(repo, fin_r2, m_fin)
        self.assertEqual(self.weigh(repo, m_fin, 28), ["orders/001-slim-code.md", "orders/012-slim-code.md"])

        # Case B & C: dropping #z1 (~~...~~) or committing intents/clean.closed releases the hold.
        for label, close_files in (
            ("dropped", {"intents/clean.md": intent_text.replace("Remove old ask paths", "~~Remove old ask paths~~")}),
            ("closed", {"intents/clean.closed": "Closed by hand.\n"}),
        ):
            with self.subTest(release=label):
                r2 = self.init_local(f"cleanup-{label}", limit=20)
                self.commit_files(r2, {"intents/clean.md": intent_text}, "add intent")
                self.weigh(r2, self.merge_files(r2, {"app.py": "x=1\n" * 30}, "over", "over"), 30)
                self.commit_files(r2, {
                    "orders/001-round-1.md": self.slim_round("001", "orders/001-slim-code.md", " Cleanup is #z1 of intents/clean.md."),
                }, "file round 1")
                land = self.merge_files(r2, {"app.py": "x=1\n" * 25}, "land", "land")
                self.record_merge(r2, "orders/001-round-1.md", land)
                self.assertEqual(self.weigh(r2, land, 25), ["orders/001-slim-code.md"])
                grown = self.merge_files(r2, {"app.py": "x=1\n" * 28}, "grow", "grow")
                self.assertEqual(self.weigh(r2, grown, 28), ["orders/001-slim-code.md"])
                self.commit_files(r2, close_files, f"release by {label}")
                after = self.merge_files(r2, {"README.md": "release\n"}, "after release", "after")
                self.assertEqual(self.weigh(r2, after, 28), ["orders/001-slim-code.md", "orders/002-slim-code.md"])

    def test_join_inheritance_swept_by_hand_revises_succeeded_and_refreshed_main(self):
        # Join round inherits cleanup declaration from the round it replaces; swept tombstone preserves merged SHA.
        repo = self.init_local("join-swept", limit=20)
        self.commit_files(repo, {
            "intents/clean.md": "# Clean\n\n## Map\n\n### Sweep\n- plans/s.md — s.\n  - Clean #z1\n",
        }, "add intent")
        self.weigh(repo, self.merge_files(repo, {"app.py": "x=1\n" * 30}, "over", "over"), 30)
        join_path = "orders/001-join-abcdef0.md"
        self.commit_files(repo, {
            "orders/001-round-1.md": self.slim_round("001", "orders/001-slim-code.md", " Belongs to intents/clean.md #z1."),
            join_path: (
                "# Remove duplicated code: joined with main\n\nORDER: 001\nROUND: 1\nREPLACES: orders/001-round-1.md\n\n"
                "## Goal\nJoin with main.\n\n## Done when\n```bash\ntrue\n```\n\n## Not asked\nNone.\n"
            ),
        }, "file round 1 and join")
        land = self.merge_files(repo, {"app.py": "x=1\n" * 25}, "land join", "land")
        self.record_merge(repo, join_path, land, swept=True)
        self.assertEqual(self.weigh(repo, land, 25), ["orders/001-slim-code.md"])
        grown = self.merge_files(repo, {"app.py": "x=1\n" * 29}, "grow", "grow")
        self.assertEqual(self.weigh(repo, grown, 29), ["orders/001-slim-code.md"])

        # A Revises: revision landed by hand sets the floor; a slimming family that ended under its limit does not.
        r_rev = self.init_local("rev-hand", limit=20)
        self.weigh(r_rev, self.merge_files(r_rev, {"app.py": "x=1\n" * 30}, "over", "over"), 30)
        rev_path = "orders/002-slim-revised.md"
        self.commit_files(r_rev, {
            "orders/001-slim-code.cut": "Cut.\n",
            rev_path: (
                "# Revised slim\n\nServes: on top\n\nRevises: orders/001-slim-code.md\n\n"
                "## Goal\nTrim.\n\n## Done when\n```bash\ntrue\n```\n\n## Not asked\nNone.\n"
            ),
        }, "cut first and file revision")
        land_rev = self.merge_files(r_rev, {"app.py": "x=1\n" * 24}, "land revision", "rev")
        self.record_merge(r_rev, rev_path, land_rev, by_hand=True)
        self.assertEqual(self.weigh(r_rev, land_rev, 24), ["orders/001-slim-code.md"])
        self.assertEqual(
            self.weigh(r_rev, self.merge_files(r_rev, {"README.md": "doc\n"}, "doc", "doc"), 24),
            ["orders/001-slim-code.md"],
        )

        # Slimming order ending under its limit (18 <= 20) does not hold back when a later merge lowers limit to 15.
        r_ok = self.init_local("succeeded-then-lowered", limit=20)
        self.weigh(r_ok, self.merge_files(r_ok, {"app.py": "x=1\n" * 25}, "over", "over"), 25)
        land_ok = self.merge_files(r_ok, {"app.py": "x=1\n" * 18}, "slim under limit", "ok")
        self.record_merge(r_ok, "orders/001-slim-code.md", land_ok)
        self.assertEqual(self.weigh(r_ok, land_ok, 18), ["orders/001-slim-code.md"])
        lowered = self.merge_files(r_ok, {"ceo.toml": "code_limit = 15\n"}, "lower limit", "low")
        self.assertEqual(self.weigh(r_ok, lowered, 18, limit=15), ["orders/001-slim-code.md", "orders/002-slim-code.md"])

        # Refreshed main inside record_on_main honors slim_held when origin/main drops back to reached count.
        (self.repo / "ceo.toml").write_text((self.repo / "ceo.toml").read_text() + "code_limit = 20\n")
        (self.repo / "app.py").write_text("x=1\n")
        self.commit_all("seed limit 20")
        ref = "refs/remotes/origin/main"
        self.merge_files(self.repo, {"app.py": "x=1\n" * 30}, "over", "over")
        ceo_scale.scale_moves(self.repo, ref)
        ceo.git("pull", "-q", "--ff-only", "origin", "main", cwd=self.repo, check=True)
        self.commit_files(self.repo, {"orders/001-round-1.md": self.slim_round("001", "orders/001-slim-code.md")}, "round 1")
        ceo.git("push", "-q", "origin", "main", cwd=self.repo, check=True)
        land_origin = self.merge_files(self.repo, {"app.py": "x=1\n" * 25}, "land 25", "land25")
        self.record_merge(self.repo, "orders/001-round-1.md", land_origin)
        ceo_scale.scale_moves(self.repo, ref)
        self.merge_files(self.repo, {"app.py": "x=1\n" * 26}, "grow 26", "grow26")

        tick = self.tmp / "tick-refresh"
        ceo.git("clone", "-q", str(self.origin), str(tick), cwd=self.tmp, check=True)
        for key, value in (("gc.auto", "0"), ("maintenance.auto", "false")):
            ceo.git("config", key, value, cwd=tick, check=True)
        self.record_merge(tick, "orders/001-round-1.md", land_origin)
        # Before tick runs scale_moves, origin/main drops back to 25 (at reached floor).
        back25 = self.merge_files(self.repo, {"app.py": "x=1\n" * 25}, "back to 25", "back25")
        self.assertEqual(self.weigh(tick, back25, 25, ref=ref), ["orders/001-slim-code.md"])


if __name__ == "__main__":
    unittest.main()
