"""Refused, floor-held, failed, limit and unfiled drafts retry, move through the decider, and move aside."""
import errno
import json
import os
import shlex
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

import ceo
import ceo_movers
from test_ceo import order_text
from test_tick import TickCase


class DraftRetry(TickCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(self.quiet)

    def quiet(self):
        held = lambda *globs: any(ceo.held(p) for root, glob in globs for p in root.glob(glob) if p.is_file())
        home, ours = self.tmp / "ceo", self.repo / ".ceo"
        self.wait_for(lambda: not held((home, "memory/*"), (ours, "plan-starts/*"), (ours, "decisions/*/launch"),
                                       (ours, "drafts/launch.lock")), "every agent ended", 120)
        self.wait_for(lambda: not held((ours, "locks/*"), (ours, "decisions/*/lock"), (ours, "draft.lock")),
                      "every lock freed", 120)

    def config(self, decider_script, drafter_script="", extra_toml="stall_minutes = 0\ndraft_minutes = 0\n"):
        seen = self.tmp / f"seen-{len(list(self.tmp.glob('seen-*')))}.jsonl"
        dec = self.tmp / f"decider-{len(list(self.tmp.glob('decider-*')))}.py"
        dec.write_text(decider_script)
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write(f"ceo = {json.dumps(shlex.join([sys.executable, '-B', str(dec), str(seen)]))}\n")
            conf.write(extra_toml)
            if drafter_script:
                dr = self.tmp / f"drafter-{len(list(self.tmp.glob('drafter-*')))}.py"
                dr.write_text(drafter_script)
                conf.write(f"[drafters]\nclear = {json.dumps(shlex.join([sys.executable, '-B', str(dr)]))}\n")
        return seen

    def ticks_until(self, check, what, limit=240):
        args = ("--worker", self.model("build"), "--reviewer", self.model("clean"))
        deadline = time.monotonic() + limit
        while not check():
            self.assertLess(time.monotonic(), deadline, f"timed out waiting for: {what}")
            if not ceo.held(self.repo / ".ceo" / "draft.lock"):
                self.tick(*args)
            time.sleep(0.25)

    def tries(self, name):
        path = self.repo / ".ceo" / "drafts" / f"{name}.json"
        return ceo.read_json(path).get("tries", []) if path.exists() else []

    def test_refused_unfiled_and_thrice_failed_drafts_move_again_with_log_tail(self):
        drafter = r'''
import json, re, sys
name = re.search(r"drafts/orders/([0-9a-z-]+)\.md", sys.stdin.read())[1]
if name == "y":
    print("HEAD-" + ("A" * 5000) + "-TAIL-MARKER", flush=True)
    sys.exit(1)
open(f"drafts/orders/{name}.md", "w").write(
    f"# Build {name}\n\nServes: on top\n\n## Goal\nBuild it.\n\n## Done when\n```bash\ntest -f built\n```\n\n## Not asked\nOther.\n"
)
print(json.dumps({"type": "result", "subtype": "success", "num_turns": 2}))
'''
        decider = r'''
import json, sys
quoted = json.loads(sys.stdin.read().split("Quoted records:\n", 1)[1])
stall = quoted["stall"]
open(sys.argv[1], "a").write(json.dumps({"stall": stall, "keys": sorted(quoted),
                                         "log": quoted.get(f".ceo/drafts/{stall.get('name')}.log", ""),
                                         "brief": quoted.get(f".ceo/drafts/{stall.get('name')}.brief", "")}) + "\n")
order = f"# Filed {stall['slug']}\n\nServes: on top\n\n## Goal\nDo it.\n\n## Done when\n```bash\ntest -f built\n```\n\n## Not asked\nOther.\n"
print(json.dumps({"decision": "file", "reason": "CEO files it.", "order": order} if stall.get("state") == "unfiled"
                 else {"decision": "cut", "reason": "Other."}))
'''
        seen = self.config(decider, drafter)
        (self.repo / "drafts" / "orders").mkdir(parents=True)
        self.git("add", "-A")
        self.git("commit", "-qm", "project with drafter and decider")
        for name in ("x", "y"):
            (self.tmp / f"brief-{name}.md").write_text(f"The owner wants {name}. Write drafts/orders/{name}.md.\n")

        lock = ceo.claim(self.repo / ".ceo" / "draft.lock")
        try:
            refused = self.ceo("draft", "clear", str(self.tmp / "brief-x.md"), "x")
            self.assertNotEqual(refused.returncode, 0)
            self.assertIn("another drafter is already running", refused.stdout + refused.stderr)
            self.assertEqual([t["ended"] for t in self.tries("x")], ["refused"])
        finally:
            os.close(lock)

        filed = lambda slug: any(f"# Filed {slug}" in p.read_text() for p in (self.repo / "orders").glob("*.md"))
        self.ticks_until(lambda: (self.repo / ".ceo" / "drafts" / "x.filed.md").is_file(), "x drafted, filed, set aside")
        self.assertTrue(filed("draft-x"))
        self.assertFalse((self.repo / "drafts" / "orders" / "x.md").exists())
        self.assertEqual([t["ended"] for t in self.tries("x")], ["refused", "finished"])

        self.assertEqual(self.ceo("draft", "clear", str(self.tmp / "brief-y.md"), "y").returncode, 1)
        self.ticks_until(lambda: filed("draft-y"), "thrice-failed draft y decided")
        self.assertEqual([t["ended"] for t in self.tries("y") if t["ended"] != "refused"], ["failed"] * 3)
        # Once decided, a subsequent pass does not decide draft-y again.
        self.quiet()
        self.assertIsNone(ceo_movers.stop(self.repo))

        rows = [json.loads(line) for line in seen.read_text().splitlines()]
        unfiled_rows = [r for r in rows if r["stall"].get("state") == "unfiled"]
        self.assertEqual([r["stall"]["slug"] for r in unfiled_rows], ["draft-x", "draft-y"])
        self.assertIn("drafts/orders/x.md", unfiled_rows[0]["keys"])
        self.assertIn("The owner wants x.", unfiled_rows[0]["brief"])
        self.assertLessEqual(len(unfiled_rows[1]["log"]), 4000)
        self.assertIn("-TAIL-MARKER", unfiled_rows[1]["log"])
        self.assertNotIn("HEAD-", unfiled_rows[1]["log"])
        self.assertEqual(list((self.repo / ".ceo" / "waiting").glob("*.json")), [])

    def test_floor_refused_draft_retried_every_pass_and_never_counted(self):
        quota_file = self.tmp / "quota.txt"
        quota_file.write_text("2\n")
        drafter = r'''
import json, re, sys
name = re.search(r"drafts/orders/([0-9a-z-]+)\.md", sys.stdin.read())[1]
open(f"drafts/orders/{name}.md", "w").write(
    f"# Build {name}\n\nServes: on top\n\n## Goal\nBuild it.\n\n## Done when\n```bash\ntest -f built\n```\n\n## Not asked\nOther.\n"
)
print(json.dumps({"type": "result", "subtype": "success", "num_turns": 1}))
'''
        decider = r'''
import json, sys
stall = json.loads(sys.stdin.read().split("Quoted records:\n", 1)[1])["stall"]
open(sys.argv[1], "a").write(json.dumps(stall) + "\n")
order = f"# Filed {stall['slug']}\n\nServes: on top\n\n## Goal\nDo it.\n\n## Done when\n```bash\ntest -f built\n```\n\n## Not asked\nOther.\n"
print(json.dumps({"decision": "file", "reason": "Filed.", "order": order}))
'''
        seen = self.config(decider, drafter,
                           f'stall_minutes = 0\ndraft_minutes = 0\nquota_floor_pct = 5\n'
                           f'[quota_cmd]\nclaude = "cat {quota_file}"\n')
        (self.repo / "drafts" / "orders").mkdir(parents=True)
        self.git("add", "-A")
        self.git("commit", "-qm", "quota floor project")
        brief = self.tmp / "brief-f.md"
        brief.write_text("Write drafts/orders/floored.md.\n")

        first = self.ceo("draft", "clear", str(brief), "floored")
        self.assertEqual(first.returncode, 2, first.stderr)
        self.assertIn("under its floor", first.stderr)
        args = ("--worker", self.model("build"), "--reviewer", self.model("clean"))
        for expected in range(2, 6):
            self.tick(*args)
            self.wait_for(lambda: len(self.tries("floored")) >= expected, f"floor retry {expected}")
            self.quiet()
        self.assertTrue(all(t["ended"] == "refused" for t in self.tries("floored")))
        self.assertFalse(seen.exists(), "a floor-refused draft woke the decider")
        self.assertFalse((self.repo / "drafts" / "orders" / "floored.md").exists())

        quota_file.write_text("50\n")
        self.ticks_until(lambda: (self.repo / ".ceo" / "drafts" / "floored.filed.md").is_file(),
                         "draft succeeded and filed once quota cleared")
        self.assertEqual(self.tries("floored")[-1]["ended"], "finished")
        self.assertEqual(list((self.repo / ".ceo" / "waiting").glob("*.json")), [])

    def test_dropped_untracked_and_committed_drafts_and_committed_filed_draft(self):
        decider = r'''
import json, sys
stall = json.loads(sys.stdin.read().split("Quoted records:\n", 1)[1])["stall"]
open(sys.argv[1], "a").write(json.dumps(stall) + "\n")
if stall.get("name") == "keep-me":
    order = "# Kept\n\nServes: on top\n\n## Goal\nDo it.\n\n## Done when\n```bash\ntest -f built\n```\n\n## Not asked\nOther.\n"
    print(json.dumps({"decision": "file", "reason": "Move committed draft to orders/.", "order": order}))
else:
    print(json.dumps({"decision": "file", "reason": "Not needed now."}))
'''
        self.config(decider)
        (self.repo / "drafts" / "orders").mkdir(parents=True)
        committed_drop = order_text("test -f built", title="Committed drop")
        committed_keep = order_text("test -f built", title="Committed keep")
        untracked_drop = order_text("test -f built", title="Untracked drop")
        (self.repo / "drafts" / "orders" / "drop-committed.md").write_text(committed_drop)
        (self.repo / "drafts" / "orders" / "keep-me.md").write_text(committed_keep)
        self.git("add", "-A")
        self.git("commit", "-qm", "two committed drafts")
        (self.repo / "drafts" / "orders" / "drop-untracked.md").write_text(untracked_drop)

        self.ticks_until(
            lambda: not self.git("ls-tree", "--name-only", "main", "--", "drafts/orders/drop-committed.md")
            and (self.repo / ".ceo" / "drafts" / "drop-untracked.dropped.md").is_file()
            and any("# Kept" in p.read_text() for p in (self.repo / "orders").glob("*.md")),
            "all three drafts moved without deletion",
        )
        for name in ("drop-committed.md", "keep-me.md", "drop-untracked.md"):
            self.assertFalse((self.repo / "drafts" / "orders" / name).exists(), name)
        self.assertEqual((self.repo / ".ceo" / "drafts" / "drop-untracked.dropped.md").read_text(), untracked_drop)
        self.assertFalse((self.repo / "drafts" / "dropped").exists())  # bug 242: no tracked copy for the gate to measure
        self.assertEqual(self.dropped_texts("drafts/orders/drop-committed.md"), [committed_drop])
        self.assertEqual(list((self.repo / ".ceo" / "waiting").glob("*.json")), [])

    def test_line_and_draft_of_same_name_are_one_stop_and_rearm_on_refusal(self):
        calls = self.tmp / "calls"
        seen = self.config(f'''
import json, sys
from pathlib import Path
stall = json.loads(sys.stdin.read().split("Quoted records:\\n", 1)[1])["stall"]
open(sys.argv[1], "a").write(json.dumps(stall) + "\\n")
c = Path({str(calls)!r})
n = int(c.read_text()) if c.exists() else 0
c.write_text(str(n + 1))
if n < 2:  # refused on initial try and second chance so applied.json records REFUSED and stop() re-arms
    print(json.dumps({{"decision": "file", "reason": "Bad order.", "order": "# Missing sections\\n"}}))
    sys.exit(0)
order = "# Same\\n\\nServes: on top\\n\\n## Goal\\nFiled from draft.\\n\\n## Done when\\n```bash\\ntest -f built\\n```\\n\\n## Not asked\\nOther.\\n"
print(json.dumps({{"decision": "file", "reason": "Filed at planned path.", "order": order}}))
''')
        (self.repo / "plans").mkdir()
        (self.repo / "plans" / "wave.md").write_text("# Wave\n\n- orders/001-same.md — same\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "plan line with matching draft")
        (self.repo / "drafts" / "orders").mkdir(parents=True)
        (self.repo / "drafts" / "orders" / "001-same.md").write_text(order_text("test -f built", title="Draft same"))

        self.ticks_until(lambda: (self.repo / "orders" / "001-same.md").is_file()
                         and (self.repo / ".ceo" / "drafts" / "001-same.filed.md").is_file()
                         # an answer landing mid-pass leaves the line's record to the next pass
                         and not (self.repo / ".ceo" / "unfiled" / "001-same.json").exists(),
                         "combined line and draft re-armed, filed and set aside")
        stops = [s for s in (json.loads(line) for line in seen.read_text().splitlines()) if s.get("state") == "unfiled"]
        self.assertEqual([s["slug"] for s in stops], ["001-same"] * 3)
        self.assertEqual(stops[0].get("path"), "orders/001-same.md")
        self.assertEqual(stops[0].get("draft"), "drafts/orders/001-same.md")
        self.assertEqual(stops[0].get("name"), "001-same")
        self.assertEqual(stops[0]["since"], stops[1]["since"])
        self.assertNotEqual(stops[0]["since"], stops[2]["since"])
        self.assertFalse((self.repo / "drafts" / "orders" / "001-same.md").exists())
        self.assertFalse((self.repo / ".ceo" / "unfiled" / "001-same.json").exists())
        self.assertEqual(list((self.repo / ".ceo" / "waiting").glob("*.json")), [])

    def test_limit_draft_counted_three_times_then_decided(self):
        drafter = r'''
import json, sys
sys.stdin.read()
print(json.dumps({"type": "result", "subtype": "error_max_turns", "num_turns": 100}))
'''
        decider = r'''
import json, sys
stall = json.loads(sys.stdin.read().split("Quoted records:\n", 1)[1])["stall"]
open(sys.argv[1], "a").write(json.dumps(stall) + "\n")
print(json.dumps({"decision": "file", "reason": "Drop after three turn limits."}))
'''
        seen = self.config(decider, drafter)
        (self.repo / "drafts" / "orders").mkdir(parents=True)
        self.git("add", "-A")
        self.git("commit", "-qm", "limit drafter")
        brief = self.tmp / "brief-lim.md"
        brief.write_text("Write drafts/orders/lim.md.\n")
        self.assertEqual(self.ceo("draft", "clear", str(brief), "lim").returncode, 1)
        self.ticks_until(lambda: seen.exists(), "thrice-limited draft decided")
        self.assertEqual([t["ended"] for t in self.tries("lim")], ["limit"] * 3)
        stops = [json.loads(line) for line in seen.read_text().splitlines()]
        self.assertEqual([s["slug"] for s in stops], ["draft-lim"])
        self.assertEqual(list((self.repo / ".ceo" / "waiting").glob("*.json")), [])

    def test_same_name_untracked_drafts_dropped_and_filed_preserve_every_archived_copy(self):
        mode_file = self.tmp / "mode.txt"
        mode_file.write_text("drop")
        decider = f'''
import json, sys
from pathlib import Path
quoted = json.loads(sys.stdin.read().split("Quoted records:\\n", 1)[1])
stall = quoted["stall"]
open(sys.argv[1], "a").write(json.dumps(stall) + "\\n")
if stall.get("state") != "unfiled":
    print(json.dumps({{"decision": "cut", "reason": "Other stop."}}))
elif Path({str(mode_file)!r}).read_text().strip() == "file":
    draft = quoted.get(stall.get("draft", ""), "")
    title = draft.splitlines()[0].lstrip("# ").strip() if draft else stall["slug"]
    order = f"# Filed {{title}}\\n\\nServes: on top\\n\\n## Goal\\nDo it.\\n\\n## Done when\\n```bash\\ntest -f built\\n```\\n\\n## Not asked\\nOther.\\n"
    print(json.dumps({{"decision": "file", "reason": "File this version.", "order": order}}))
else:
    print(json.dumps({{"decision": "file", "reason": "Set this version aside."}}))
'''
        drafter = r'''
import sys
from pathlib import Path
version = sys.stdin.read().splitlines()[-1]
Path("drafts/orders/pipeline.md").write_text(
    f"# Pipeline draft {version}\n\nServes: on top\n\n## Goal\nBuild {version}.\n\n"
    "## Done when\n```bash\ntest -f built\n```\n\n## Not asked\nOther.\n"
)
'''
        seen = self.config(decider, drafter)
        (self.repo / "drafts" / "orders").mkdir(parents=True)
        self.git("add", "-A")
        self.git("commit", "-qm", "drafter and switchable decider")
        active = self.repo / "drafts" / "orders" / "pipeline.md"
        brief = self.tmp / "brief.md"
        archive = self.repo / ".ceo" / "drafts"
        saved = lambda: {p.read_bytes() for p in archive.rglob("*.md") if p.is_file()}

        # Three distinct untracked drafts with the same name dropped in turn keep every archived copy.
        dropped = []
        for version in ("first", "second", "third"):
            brief.write_text(version + "\n")
            done = self.ceo("draft", "clear", str(brief), "pipeline")
            self.assertEqual(done.returncode, 0, done.stderr)
            dropped.append(active.read_bytes())
            self.ticks_until(lambda: not active.exists(), f"archive dropped {version}", limit=60)
            self.quiet()
        self.assertEqual(len(set(dropped)), 3)
        self.assertEqual((archive / "pipeline.dropped.md").read_bytes(), dropped[0])
        self.assertEqual((archive / "pipeline.dropped-2.md").read_bytes(), dropped[1])
        self.assertEqual((archive / "pipeline.dropped-3.md").read_bytes(), dropped[2])

        # Two distinct untracked drafts with the same name filed in turn keep both archived copies too,
        # even when the second draft carries an mtime no newer than the first.
        mode_file.write_text("file")
        filed_versions = []
        first_mtime = None
        for idx, version in enumerate(("alpha", "beta")):
            text = order_text("test -f built", title=f"Pipeline filed {version}").encode()
            active.write_bytes(text)
            if idx == 0:
                first_mtime = active.stat().st_mtime
            else:
                os.utime(active, (first_mtime, first_mtime))
            filed_versions.append(text)
            self.ticks_until(lambda: not active.exists(), f"archive filed {version}", limit=60)
            self.quiet()
        self.assertEqual((archive / "pipeline.filed.md").read_bytes(), filed_versions[0])
        self.assertEqual((archive / "pipeline.filed-2.md").read_bytes(), filed_versions[1])
        self.assertTrue(set(dropped + filed_versions).issubset(saved()))
        filed_titles = {p.read_text().splitlines()[0] for p in (self.repo / "orders").glob("*.md")}
        self.assertIn("# Filed Pipeline filed alpha", filed_titles)
        self.assertIn("# Filed Pipeline filed beta", filed_titles)
        unfiled_stops = [s for s in (json.loads(line) for line in seen.read_text().splitlines()) if s.get("state") == "unfiled"]
        self.assertEqual([s["slug"] for s in unfiled_stops], ["draft-pipeline"] * 5)

    def dropped_texts(self, path):
        """Each committed version of path that a commit on main deleted, oldest first: Git history keeps them."""
        shas = self.git("log", "--reverse", "--format=%H", "--diff-filter=D", "main", "--", path).split()
        return [self.git("show", f"{sha}^:{path}") + "\n" for sha in shas]

    def test_same_name_committed_drafts_dropped_preserve_every_archived_copy_and_exdev_fallback(self):
        decider = r'''
import json, sys
stall = json.loads(sys.stdin.read().split("Quoted records:\n", 1)[1])["stall"]
open(sys.argv[1], "a").write(json.dumps(stall) + "\n")
print(json.dumps({"decision": "file", "reason": "Drop this committed version."}))
'''
        self.config(decider)
        (self.repo / "drafts" / "orders").mkdir(parents=True)
        self.git("add", "-A")
        self.git("commit", "-qm", "committed drop decider")

        active = self.repo / "drafts" / "orders" / "pipeline.md"
        dropped_dir = self.repo / "drafts" / "dropped"
        versions = []
        for idx, version in enumerate(("one", "two", "three"), 1):
            if idx == 3:
                # An untracked file occupying the next dropped name must also stay untouched.
                dropped_dir.mkdir(parents=True, exist_ok=True)
                (dropped_dir / "pipeline-3.md").write_text("untracked obstacle\n")
            text = order_text("test -f built", title=f"Committed pipeline {version}")
            versions.append(text)
            active.parent.mkdir(parents=True, exist_ok=True)
            active.write_text(text)
            self.git("add", "drafts/orders/pipeline.md")
            self.git("commit", "-qm", f"commit draft {version}")
            self.ticks_until(lambda: not active.exists(), f"drop committed {version}", limit=60)
            self.quiet()

        self.assertEqual([p.name for p in dropped_dir.iterdir()], ["pipeline-3.md"])
        self.assertEqual((dropped_dir / "pipeline-3.md").read_text(), "untracked obstacle\n")
        self.assertEqual(self.dropped_texts("drafts/orders/pipeline.md"), versions)

        # _move_aside also preserves existing entries (including dangling symlinks) under EXDEV fallback.
        archive = self.repo / ".ceo" / "drafts"
        archive.mkdir(parents=True, exist_ok=True)
        (archive / "xdev.dropped.md").write_bytes(b"original\n")
        os.symlink(archive / "missing-target.md", archive / "xdev.dropped-2.md")
        src = self.repo / "drafts" / "orders" / "xdev.md"
        src.parent.mkdir(parents=True, exist_ok=True)
        src.write_bytes(b"moved-cross-dev\n")
        with mock.patch.object(ceo_movers.os, "link", side_effect=OSError(errno.EXDEV, "cross-device")):
            dest = ceo_movers._move_aside(src, archive, "xdev", "dropped")
        self.assertEqual(dest, archive / "xdev.dropped-3.md")
        self.assertFalse(src.exists())
        self.assertEqual((archive / "xdev.dropped.md").read_bytes(), b"original\n")
        self.assertTrue((archive / "xdev.dropped-2.md").is_symlink())
        self.assertEqual(dest.read_bytes(), b"moved-cross-dev\n")

    def test_concurrent_same_name_draft_during_aside_preserves_archived_copy_and_retries(self):
        drafter = r'''
import sys
from pathlib import Path
version = sys.stdin.read().splitlines()[-1]
Path("drafts/orders/pipeline.md").write_text(
    f"# Pipeline {version}\n\nServes: on top\n\n## Goal\nBuild {version}.\n\n"
    "## Done when\n```bash\ntest -f built\n```\n\n## Not asked\nOther work.\n"
)
'''
        self.config('print(\'{"decision":"file","reason":"Set the draft aside."}\')', drafter)
        self.git("add", "ceo.toml")
        self.git("commit", "-qm", "configure drop decider and versioned drafter")
        active = self.repo / "drafts" / "orders" / "pipeline.md"
        archive = self.repo / ".ceo" / "drafts"
        archived = archive / "pipeline.dropped.md"
        brief = self.tmp / "brief.md"

        brief.write_text("first\n")
        first = self.ceo("draft", "clear", str(brief), "pipeline")
        self.assertEqual(first.returncode, 0, first.stderr)
        original = active.read_bytes()
        self.tick("--worker", self.model("build"), "--reviewer", self.model("clean"))
        self.quiet()
        self.assertTrue(active.is_file() and not archived.exists())

        brief.write_text("second\n")
        triggered = []

        def after_publication(move):
            def run(src, dst, *args, **kwargs):
                result = move(src, dst, *args, **kwargs)
                if Path(dst) == archived:
                    drafted = self.ceo("draft", "clear", str(brief), "pipeline")
                    triggered.append((drafted.returncode, drafted.stderr))
                return result
            return run

        with mock.patch.object(ceo_movers.os, "link", after_publication(ceo_movers.os.link)), \
             mock.patch.object(ceo_movers.os, "replace", after_publication(ceo_movers.os.replace)):
            ceo_movers.aside(self.repo)

        self.assertEqual(len(triggered), 1)
        self.assertNotEqual(triggered[0][0], 0)
        self.assertIn("another drafter is already running", triggered[0][1])
        self.assertEqual(archived.read_bytes(), original)
        self.assertFalse(active.exists())
        self.assertEqual([p.name for p in archive.glob(".pipeline.*")], [])

        # The refused concurrent draft keeps its newer brief and is retried, decided, and archived separately.
        self.ticks_until(lambda: (archive / "pipeline.dropped-2.md").is_file() and not active.exists(),
                         "retry and archive concurrent second draft", limit=60)
        self.quiet()
        self.assertEqual((archive / "pipeline.dropped.md").read_bytes(), original)
        self.assertIn(b"# Pipeline second\n", (archive / "pipeline.dropped-2.md").read_bytes())

    def test_concurrent_filed_draft_staging_and_direct_write_preserve_archived_bytes(self):
        decider = r'''
import json, sys
quoted = json.loads(sys.stdin.read().split("Quoted records:\n", 1)[1])
stall = quoted["stall"]
draft = quoted.get(stall.get("draft", ""), "")
title = draft.splitlines()[0].lstrip("# ").strip() if draft else stall["slug"]
order = (f"# Filed {title}\n\nServes: on top\n\n## Goal\nDo it.\n\n"
         "## Done when\n```bash\ntest -f built\n```\n\n## Not asked\nOther.\n")
print(json.dumps({"decision": "file", "reason": "File this draft.", "order": order}))
'''
        drafter = r'''
import sys
from pathlib import Path
version = sys.stdin.read().splitlines()[-1]
Path("drafts/orders/pipeline.md").write_text(
    f"# Pipeline {version}\n\nServes: on top\n\n## Goal\nBuild {version}.\n\n"
    "## Done when\n```bash\ntest -f built\n```\n\n## Not asked\nOther.\n"
)
'''
        self.config(decider, drafter)
        self.git("add", "ceo.toml")
        self.git("commit", "-qm", "configure file decider and versioned drafter")
        active = self.repo / "drafts" / "orders" / "pipeline.md"
        archive = self.repo / ".ceo" / "drafts"
        archived = archive / "pipeline.filed.md"
        brief = self.tmp / "brief.md"

        brief.write_text("first\n")
        first = self.ceo("draft", "clear", str(brief), "pipeline")
        self.assertEqual(first.returncode, 0, first.stderr)
        original = active.read_bytes()
        self.tick("--worker", self.model("build"), "--reviewer", self.model("clean"))
        self.quiet()
        self.assertTrue(active.is_file() and not archived.exists())

        # Start a same-name draft both right after staging (os.replace) and right after publication (os.link).
        brief.write_text("second\n")
        events = []

        def hook(label, move):
            def run(src, dst, *args, **kwargs):
                result = move(src, dst, *args, **kwargs)
                if label == "stage" and Path(src) == active or label == "publish" and Path(dst) == archived:
                    drafted = self.ceo("draft", "clear", str(brief), "pipeline")
                    events.append((label, drafted.returncode, drafted.stderr))
                return result
            return run

        with mock.patch.object(ceo_movers.os, "replace", hook("stage", ceo_movers.os.replace)), \
             mock.patch.object(ceo_movers.os, "link", hook("publish", ceo_movers.os.link)):
            ceo_movers.aside(self.repo)

        self.assertEqual([label for label, _, _ in events], ["stage", "publish"])
        for _, code, err in events:
            self.assertNotEqual(code, 0)
            self.assertIn("another drafter is already running", err)
        self.assertEqual(archived.read_bytes(), original)

        self.ticks_until(lambda: (archive / "pipeline.filed-2.md").is_file() and not active.exists(),
                         "retry and archive concurrent filed second draft", limit=60)
        self.quiet()
        self.assertEqual((archive / "pipeline.filed.md").read_bytes(), original)
        self.assertIn(b"# Pipeline second\n", (archive / "pipeline.filed-2.md").read_bytes())

        # Even without draft.lock, a concurrent in-place write during _move_aside cannot corrupt the archive
        # or lose the newly written draft, on both same-FS and EXDEV cross-device moves, or for hard-linked drafts.
        for name, xdev in (("samefs", False), ("crossdev", True)):
            src = self.repo / "drafts" / "orders" / f"{name}.md"
            first_bytes, second_bytes = f"first-{name}\n".encode(), f"second-{name}\n".encode()
            src.write_bytes(first_bytes)
            target = archive / f"{name}.dropped.md"
            real_link = ceo_movers.os.link

            def race_write(s, d, *args, **kwargs):
                res = real_link(s, d, *args, **kwargs)
                if Path(d) == target:
                    src.write_bytes(second_bytes)
                return res

            patches = [mock.patch.object(ceo_movers.os, "link", race_write)]
            if xdev:
                patches.append(mock.patch.object(ceo_movers.os, "replace", side_effect=OSError(errno.EXDEV, "xdev")))
            with patches[0], (patches[1] if xdev else mock.patch.object(ceo_movers.os, "replace", ceo_movers.os.replace)):
                dest = ceo_movers._move_aside(src, archive, name, "dropped")
            self.assertEqual(dest, target)
            self.assertEqual(target.read_bytes(), first_bytes)
            self.assertEqual(src.read_bytes(), second_bytes)
            src.unlink()

        linked = self.repo / "drafts" / "orders" / "hardlinked.md"
        peer = self.tmp / "hardlinked-peer.md"
        linked.write_bytes(b"original-hardlinked\n")
        os.link(linked, peer)
        dest = ceo_movers._move_aside(linked, archive, "hardlinked", "dropped")
        peer.write_bytes(b"mutated-through-peer\n")
        self.assertEqual(dest.read_bytes(), b"original-hardlinked\n")
        self.assertFalse(linked.exists())

        # An archive that takes no draft, its disk failing, leaves the draft its name and no staging folder behind.
        for code in (errno.EIO, errno.ENOSPC):
            stuck = self.repo / "drafts" / "orders" / "stuck.md"
            stuck.write_bytes(b"kept\n")
            with mock.patch.object(ceo_movers.os, "link", side_effect=OSError(code, "disk")), self.assertRaises(OSError):
                ceo_movers._move_aside(stuck, archive, "stuck", "dropped")
            self.assertEqual(stuck.read_bytes(), b"kept\n")
            self.assertEqual(list(archive.glob("*stuck*")) + list(archive.glob(".stuck*")), [])
        stuck.unlink()

        # A draft finished after an earlier decision is not discarded by aside() even with a coarse/stale mtime.
        stale_key = "a" * 64
        stale_dir = self.repo / ".ceo" / "decisions" / stale_key
        stale_dir.mkdir(parents=True, exist_ok=True)
        ceo.write_json(stale_dir / "stall.json", {"slug": "draft-fresh", "state": "unfiled", "name": "fresh",
                                                  "draft": "drafts/orders/fresh.md"})
        ceo.write_json(stale_dir / "applied.json", {"decision": "file", "reason": "Old drop.",
                                                    "time": "2026-12-17T08:00:00.100000+00:00"})
        fresh_src = self.repo / "drafts" / "orders" / "fresh.md"
        fresh_src.write_text(order_text("test -f built", title="Fresh draft"))
        os.utime(fresh_src, (1000, 1000))
        ceo.write_json(archive / "fresh.json", {"kind": "clear", "brief": ".ceo/drafts/fresh.brief", "timeout": 60,
                                                "tries": [{"at": "2026-12-17T08:00:00.100001+00:00",
                                                           "ended": "finished", "why": ""}]})
        ceo_movers.aside(self.repo)
        self.assertTrue(fresh_src.is_file())
        self.assertFalse((archive / "fresh.dropped.md").exists())


if __name__ == "__main__":
    unittest.main()
