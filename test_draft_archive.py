"""Draft archive locking, cross-draft revision retries, and post-decision drafter exits."""
import os
import unittest
from pathlib import Path
from unittest import mock

import ceo
import ceo_decisions
import ceo_movers
import test_draft_retry
import test_tick


class DraftArchiveRaces(test_tick.TickCase):
    quiet = test_draft_retry.DraftRetry.quiet
    config = test_draft_retry.DraftRetry.config
    ticks_until = test_draft_retry.DraftRetry.ticks_until
    tries = test_draft_retry.DraftRetry.tries

    def setUp(self):
        super().setUp()
        self.addCleanup(self.quiet)

    def test_new_same_name_draft_before_mover_and_during_scan_preserves_decided_bytes(self):
        mode = self.tmp / "mode.txt"
        mode.write_text("drop")
        decider = f'''
import json, sys
from pathlib import Path
quoted = json.loads(sys.stdin.read().split("Quoted records:\\n", 1)[1])
stall = quoted["stall"]
if Path({str(mode)!r}).read_text().strip() == "file":
    draft = quoted.get(stall.get("draft", ""), "")
    title = draft.splitlines()[0].lstrip("# ").strip() if draft else stall["slug"]
    order = (f"# Filed {{title}}\\n\\nServes: on top\\n\\n## Goal\\nBuild it.\\n\\n"
             "## Done when\\n```bash\\ntest -f built\\n```\\n\\n## Not asked\\nOther work.\\n")
    print(json.dumps({{"decision": "file", "reason": "File this version.", "order": order}}))
else:
    print(json.dumps({{"decision": "file", "reason": "Set this version aside."}}))
'''
        drafter = r'''
import sys
from pathlib import Path
version = sys.stdin.read().splitlines()[-1]
if version == "fail":
    Path("drafts/orders/pipeline.md").write_text("half written\n")
    raise SystemExit(1)
Path("drafts/orders/pipeline.md").write_text(
    f"# Pipeline {version}\n\nServes: on top\n\n## Goal\nBuild {version}.\n\n"
    "## Done when\n```bash\ntest -f built\n```\n\n## Not asked\nOther work.\n"
)
'''
        self.config(decider, drafter)
        self.git("add", "ceo.toml")
        self.git("commit", "-qm", "configure switchable decider and versioned drafter")
        repo = self.repo
        active = repo / "drafts" / "orders" / "pipeline.md"
        archive = repo / ".ceo" / "drafts"
        brief = self.tmp / "brief.md"
        args = ("--worker", self.model("build"), "--reviewer", self.model("clean"))

        # 1. Drop decision saved; before aside() ever runs, a new same-name draft starts and succeeds.
        brief.write_text("first-drop\n")
        self.assertEqual(self.ceo("draft", "clear", str(brief), "pipeline").returncode, 0)
        first_drop = active.read_bytes()
        self.tick(*args)
        self.quiet()
        self.assertEqual(active.read_bytes(), first_drop)
        self.assertEqual(list(archive.glob("pipeline.*.md")), [])

        brief.write_text("second-scan\n")
        second = self.ceo("draft", "clear", str(brief), "pipeline")
        self.assertEqual(second.returncode, 0, second.stderr)
        second_scan = active.read_bytes()
        self.assertIn(b"# Pipeline second-scan\n", second_scan)
        self.assertEqual((archive / "pipeline.dropped.md").read_bytes(), first_drop)
        # Running aside() afterward must leave the newly drafted second version in place.
        ceo_movers.aside(repo)
        self.assertEqual(active.read_bytes(), second_scan)

        # 2. Drop decision saved; a same-name draft starts while aside() is scanning decisions:
        #    draft.lock holds it off, the decided bytes are archived, and the tick retries the new brief.
        self.tick(*args)
        self.quiet()
        rel = str(active.relative_to(repo))
        real_index = ceo_movers._applied_index
        brief.write_text("third-after-scan\n")
        seen_scan = []

        def during_scan(target_repo):
            records = real_index(target_repo)
            if not seen_scan and rel in records[2]:
                res = self.ceo("draft", "clear", str(brief), "pipeline")
                seen_scan.append((res.returncode, res.stderr))
            return records

        with mock.patch.object(ceo_movers, "_applied_index", during_scan):
            ceo_movers.aside(repo)
        self.assertEqual(len(seen_scan), 1)
        self.assertNotEqual(seen_scan[0][0], 0)
        self.assertIn("another drafter is already running", seen_scan[0][1])
        self.assertEqual((archive / "pipeline.dropped-2.md").read_bytes(), second_scan)
        self.ticks_until(lambda: (archive / "pipeline.dropped-3.md").is_file() and not active.exists(),
                         "retry and archive the draft refused during decision scan", limit=60)
        self.quiet()
        self.assertIn(b"# Pipeline third-after-scan\n", (archive / "pipeline.dropped-3.md").read_bytes())

        # 3. File decision saved; before aside() runs, a new same-name draft starts and FAILS:
        #    the decided version stays archived and is not restored over drafts/orders/.
        mode.write_text("file")
        brief.write_text("fourth-file\n")
        self.assertEqual(self.ceo("draft", "clear", str(brief), "pipeline").returncode, 0)
        fourth_file = active.read_bytes()
        self.tick(*args)
        self.quiet()
        self.assertEqual(active.read_bytes(), fourth_file)
        self.assertFalse((archive / "pipeline.filed.md").exists())

        brief.write_text("fail\n")
        failed = self.ceo("draft", "clear", str(brief), "pipeline")
        self.assertEqual(failed.returncode, 1, failed.stderr)
        self.assertEqual((archive / "pipeline.filed.md").read_bytes(), fourth_file)
        self.assertFalse(active.exists())

    def test_revision_refused_during_archive_still_runs_after_older_draft_is_decided_and_archived(self):
        drafter = r'''
import sys
from pathlib import Path
name, version = sys.stdin.read().splitlines()[-1].split()
Path(f"drafts/orders/{name}.md").write_text(
    f"# Pipeline {name} {version}\n\nServes: on top\n\n## Goal\nBuild {version}.\n\n"
    "## Done when\n```bash\ntest -f built\n```\n\n## Not asked\nOther work.\n"
)
'''
        self.config('print(\'{"decision":"file","reason":"Set this version aside."}\')', drafter)
        self.git("add", "ceo.toml")
        self.git("commit", "-qm", "configure drop decider and named drafter")
        repo = self.repo
        archive = repo / ".ceo" / "drafts"
        alpha = archive / "alpha.dropped.md"
        beta_first = archive / "beta.dropped.md"
        beta_second = archive / "beta.dropped-2.md"
        active_beta = repo / "drafts" / "orders" / "beta.md"
        brief = self.tmp / "brief.md"
        args = ("--worker", self.model("build"), "--reviewer", self.model("clean"))

        def draft(name, version):
            brief.write_text(f"{name} {version}\n")
            return self.ceo("draft", "clear", str(brief), name)

        for name in ("alpha", "beta"):
            res = draft(name, "first")
            self.assertEqual(res.returncode, 0, res.stderr)
        beta_v1_bytes = active_beta.read_bytes()

        self.tick(*args)
        self.quiet()
        self.assertIn("drafts/orders/alpha.md", ceo_movers._applied_index(repo)[2])

        # Refuse a revision to beta while aside() holds draft.lock archiving alpha.
        real_link = ceo_movers.os.link
        refused = []

        def alongside_archive(src, dest, *a, **kw):
            real_link(src, dest, *a, **kw)
            if Path(dest) == alpha:
                refused.append(draft("beta", "second"))

        with mock.patch.object(ceo_movers.os, "link", alongside_archive):
            ceo_movers.aside(repo)
        self.assertEqual(len(refused), 1)
        self.assertNotEqual(refused[0].returncode, 0)
        self.assertIn("another drafter is already running", refused[0].stderr)
        refused_ts = ceo_movers._ts(self.tries("beta")[-1]["at"])

        # Decide and archive the older beta draft AFTER the revision was refused (T_decided > T_refused).
        stall = ceo_movers.stop(repo)
        self.assertIsNotNone(stall)
        self.assertEqual(stall["slug"], "draft-beta")
        dispatched = {}
        ceo_decisions.dispatch(repo, 60, dispatched, stall)
        for proc in dispatched.values():
            proc.wait(timeout=30)
        self.quiet()
        beta_decisions = ceo_movers._applied_index(repo)[1].get("beta", [])
        self.assertTrue(any(row[-1] > refused_ts for row in beta_decisions), beta_decisions)
        ceo_movers.aside(repo)
        self.assertEqual(beta_first.read_bytes(), beta_v1_bytes)
        self.assertFalse(active_beta.exists())

        # The tick must still run the refused beta revision even though the older draft was decided and archived later.
        self.ticks_until(lambda: beta_second.is_file() and not active_beta.exists(),
                         "run, decide and archive the beta revision after beta v1 was archived", limit=60)
        self.quiet()
        self.assertEqual(beta_first.read_bytes(), beta_v1_bytes)
        self.assertIn(b"# Pipeline beta second\n", beta_second.read_bytes())

        # A manual edit newer than a refused revision must not be overwritten by redraft().
        gamma_active = repo / "drafts" / "orders" / "gamma.md"
        self.assertEqual(draft("gamma", "first").returncode, 0)
        lock = ceo.claim(repo / ".ceo" / "draft.lock")
        try:
            res = draft("gamma", "second")
            self.assertNotEqual(res.returncode, 0)
        finally:
            os.close(lock)
        manual = ("# Pipeline gamma manual\n\nServes: on top\n\n## Goal\nManual edit.\n\n"
                  "## Done when\n```bash\ntest -f built\n```\n\n## Not asked\nOther work.\n").encode()
        gamma_active.write_bytes(manual)
        children = {}
        ceo_movers.redraft(repo, children)
        self.assertEqual(children, {})
        self.assertEqual(gamma_active.read_bytes(), manual)

    def _run_plan_line_drafter_race(self, mode):
        decider = r'''
import json, sys
quoted = json.loads(sys.stdin.read().split("Quoted records:\n", 1)[1])
draft = quoted.get(quoted["stall"].get("draft"), "")
order = draft.replace("Build the pipeline.", "Build the corrected pipeline.") if draft else ""
print(json.dumps({"decision": "file", "reason": "File corrected draft.", **({"order": order} if order else {})}))
'''
        drafter = r'''
import sys, time
from pathlib import Path
mode = sys.stdin.read().splitlines()[-1]
fence = chr(96) * 3
first = (
    "# Pipeline\n\nServes: on top\n\n## Goal\nBuild the pipeline.\n\n"
    f"## Done when\n{fence}bash\ntest -f built\n{fence}\n\n## Not asked\nOther work.\n"
)
target = Path("drafts/orders/001-pipeline.md")
target.write_text(first)
Path(".ceo/drafts/written").touch()
while not Path(".ceo/drafts/release").exists():
    time.sleep(0.05)
if mode == "same":
    time.sleep(0.02)
    target.write_text(first)
else:
    target.write_text(first.replace("# Pipeline", "# Revised later"))
'''
        self.config(decider, drafter)
        repo = self.repo
        (repo / "plans").mkdir()
        (repo / "plans" / "wave.md").write_text("# Wave\n\n- orders/001-pipeline.md — Build the pipeline.\n")
        self.git("add", "ceo.toml", "plans/wave.md")
        self.git("commit", "-qm", "plan line with running drafter")
        brief = self.tmp / "brief.md"
        brief.write_text(mode + "\n")
        active = repo / "drafts" / "orders" / "001-pipeline.md"
        planned = repo / "orders" / "001-pipeline.md"
        release = repo / ".ceo" / "drafts" / "release"
        args = ("--worker", self.model("build"), "--reviewer", self.model("clean"))
        proc = self.ceo_bg("draft", "clear", str(brief), "001-pipeline", "--timeout", "60")
        try:
            self.wait_for((repo / ".ceo" / "drafts" / "written").is_file, "drafter wrote initial draft")
            original = active.read_bytes()
            self.tick(*args)
            self.wait_for(planned.is_file, "plan line filed while drafter running")
            self.assertIn(b"Build the corrected pipeline.", planned.read_bytes())
            self.assertNotEqual(planned.read_bytes(), original)
            self.assertIsNone(proc.poll())
        finally:
            if release.parent.is_dir():
                release.touch()
        _, err = proc.communicate(timeout=15)
        self.assertEqual(proc.returncode, 0, err)
        self.quiet()
        return original, active, args

    def test_plan_line_filing_corrected_draft_archives_it_after_drafter_exits(self):
        original, active, args = self._run_plan_line_drafter_race("same")
        for _ in range(2):
            self.tick(*args)
            self.quiet()
        self.assertFalse(active.exists(), "the decided draft still sits in drafts/orders/")
        self.assertEqual((self.repo / ".ceo" / "drafts" / "001-pipeline.filed.md").read_bytes(), original)
        filed_names = sorted(p.name for p in (self.repo / "orders").glob("*.md"))
        self.assertEqual(filed_names, ["001-pipeline.md"], f"unexpected orders filed: {filed_names}")

    def test_plan_line_decision_keeps_draft_rewritten_with_newer_bytes_before_drafter_exits(self):
        _, active, _ = self._run_plan_line_drafter_race("changed")
        ceo_movers.aside(self.repo)
        self.assertTrue(active.is_file(), "aside() discarded a draft rewritten with newer bytes after the decision")
        self.assertIn(b"# Revised later\n", active.read_bytes())
        self.assertFalse((self.repo / ".ceo" / "drafts" / "001-pipeline.filed.md").exists())

    def test_dropped_draft_edited_after_decision_archives_quoted_bytes_and_keeps_edit(self):
        self.config('print(\'{"decision":"file","reason":"Set this version aside."}\')', r'''
import sys
from pathlib import Path
version = sys.stdin.read().splitlines()[-1]
Path("drafts/orders/pipeline.md").write_text(
    f"# Pipeline {version}\n\nServes: on top\n\n## Goal\nBuild it.\n\n"
    "## Done when\n```bash\ntest -f built\n```\n\n## Not asked\nOther work.\n")
''')
        self.git("add", "ceo.toml")
        self.git("commit", "-qm", "configure the drafter and a dropping decider")
        repo, args = self.repo, ("--worker", self.model("build"), "--reviewer", self.model("clean"))
        active, archive = repo / "drafts" / "orders" / "pipeline.md", repo / ".ceo" / "drafts"
        brief = self.tmp / "brief.md"
        brief.write_text("first\n")
        self.assertEqual(self.ceo("draft", "clear", str(brief), "pipeline").returncode, 0)
        quoted = active.read_bytes()
        self.tick(*args)
        self.quiet()
        self.assertTrue(any((repo / ".ceo" / "decisions").glob("*/applied.json")), "the drop decision was not applied")
        self.assertEqual(active.read_bytes(), quoted, "the draft moved before it was edited")
        edited = quoted.replace(b"# Pipeline first", b"# Pipeline edited by hand")
        active.write_bytes(edited)
        ceo_movers.aside(repo)
        self.assertEqual((archive / "pipeline.dropped-quoted.md").read_bytes(), quoted)
        self.assertEqual(active.read_bytes(), edited, "the edit made after the decision was archived as decided")
        ceo_movers.aside(repo)
        self.assertEqual(sorted(p.name for p in archive.glob("pipeline.*.md")), ["pipeline.dropped-quoted.md"])


if __name__ == "__main__":
    unittest.main()
