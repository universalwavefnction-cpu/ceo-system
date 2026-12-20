"""Project Node runtime selection and refusal across run, review, replay box, recovery, night and door."""
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import ceo_agents
import ceo_review
import ceo_run
from test_ceo import order_text
from test_door import DoorCase
from tools import replay_box, runtime


def make_node(folder, version, *, name="node", body=None):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    script = body or f"#!/bin/sh\nprintf '%s\\n' '{version}'\n"
    path.write_text(script, encoding="utf-8")
    path.chmod(0o755)
    return path


class PinParsing(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()

    def test_parse_and_match_exact_prefix_and_prerelease_pins(self):
        self.assertEqual(runtime.parse_pin("24.21.0"), ((24, 21, 0), None, "v24.21.0"))
        self.assertEqual(runtime.parse_pin("v24.21.0"), ((24, 21, 0), None, "v24.21.0"))
        self.assertEqual(runtime.parse_pin("24.21"), ((24, 21), None, "v24.21"))
        self.assertEqual(runtime.parse_pin("v24"), ((24,), None, "v24"))
        self.assertEqual(runtime.parse_pin("24.21.0-rc.1"), ((24, 21, 0), "rc.1", "v24.21.0-rc.1"))
        for bad in ("", "lts/*", "node", "V24.21.0", "024.21.0", "24.01.0", "24.x", ">=24", "^24.0.0",
                    "24.21.0-", "24.21.0-rc..1", "\u0662\u0664.21.0", "\u00b2\u2074.0.0", "9" * 5000):
            self.assertIsNone(runtime.parse_pin(bad), bad)
        stable = runtime.parse_version("v24.21.0\n")
        pre = runtime.parse_version("v24.21.0-rc.1\r\n")
        self.assertTrue(runtime.matches(stable, runtime.parse_pin("24")))
        self.assertTrue(runtime.matches(stable, runtime.parse_pin("24.21")))
        self.assertTrue(runtime.matches(stable, runtime.parse_pin("v24.21.0")))
        self.assertFalse(runtime.matches(stable, runtime.parse_pin("24.21.0-rc.1")))
        self.assertFalse(runtime.matches(pre, runtime.parse_pin("24")))
        self.assertFalse(runtime.matches(pre, runtime.parse_pin("24.21")))
        self.assertFalse(runtime.matches(pre, runtime.parse_pin("24.21.0")))
        self.assertTrue(runtime.matches(pre, runtime.parse_pin("24.21.0-rc.1")))

    def test_pin_files_package_json_compatibility_conflicts_and_ceo_toml(self):
        tree = self.root / "repo"
        tree.mkdir()
        (tree / ".node-version").write_bytes(b"\xef\xbb\xbf# comment\r\n\r\n24.21.0  # prod\r\n")
        (tree / ".nvmrc").write_text("v24\n", encoding="utf-8")
        (tree / "package.json").write_text(json.dumps({"engines": {"node": "= v24.21.0"}}), encoding="utf-8")
        self.assertEqual(runtime.read_pin(tree, tree), (None, (".node-version", ((24, 21, 0), None, "v24.21.0"))))

        (tree / ".node-version").write_text("24\n", encoding="utf-8")
        self.assertEqual(runtime.read_pin(tree, tree), (None, ("package.json", ((24, 21, 0), None, "v24.21.0"))))

        (tree / ".nvmrc").write_text("v22.20.0\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, r"conflicting Node pins.*v24.*v22\.20\.0"):
            runtime.read_pin(tree, tree)

        # Explicit ceo.toml version overrides aliases or conflicting repo files.
        (tree / ".nvmrc").write_text("lts/krypton\n", encoding="utf-8")
        self.assertEqual(runtime.read_pin(tree, tree, {"node": "24.21.0"}),
                         (None, ("ceo.toml", ((24, 21, 0), None, "v24.21.0"))))

        (tree / ".node-version").unlink()
        with self.assertRaisesRegex(ValueError, r"unsupported Node pin 'lts/krypton' in \.nvmrc"):
            runtime.read_pin(tree, tree)
        (tree / ".nvmrc").write_text("24.21.0\n22.20.0\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, r"multiple lines"):
            runtime.read_pin(tree, tree)
        (tree / ".nvmrc").write_bytes(b"\xff\xfe")
        with self.assertRaisesRegex(ValueError, r"invalid UTF-8"):
            runtime.read_pin(tree, tree)
        (tree / ".nvmrc").write_text("24.21.0" + " " * runtime.PIN_MAX, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, r"larger than"):
            runtime.read_pin(tree, tree)
        (tree / ".nvmrc").write_text("# comment only\n\n", encoding="utf-8")

        # package.json semver ranges, malformed JSON, NaN, and deep nesting are ignored.
        for content in (
            json.dumps({"engines": {"node": ">=20 <26"}}),
            json.dumps({"engines": {"node": "^24.21.0"}}),
            json.dumps({"engines": {"node": "==24.21.0"}}),
            json.dumps({"engines": {"node": "20 || 24"}}),
            "{not json",
            '{"x": NaN, "engines": {"node": "24.21.0"}}',
            "[" * 1500 + "]" * 1500,
        ):
            (tree / "package.json").write_text(content, encoding="utf-8")
            self.assertEqual(runtime.read_pin(tree, tree), (None, None), content[:40])

        # ceo.toml rejects booleans, floats, ints, empty strings, relative paths, and bad versions.
        for bad in (True, 24, 24.2, "", "  ", "bin/node", "lts/*"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                runtime.read_pin(tree, tree, {"node": bad})

        # Explicit ceo.toml binary checks version against repo pin.
        (tree / ".node-version").write_text("24.21.0\n", encoding="utf-8")
        n22 = make_node(self.root / "b22", "v22.20.0")
        n24 = make_node(self.root / "b24", "v24.21.0")
        self.assertEqual(runtime.select_node(tree, {"node": str(n24)}, {"PATH": ""}), str(n24))
        with self.assertRaisesRegex(ValueError, r"v24\.21\.0.*v22\.20\.0"):
            runtime.select_node(tree, {"node": str(n22)}, {"PATH": ""})
        with self.assertRaisesRegex(ValueError, r"not an executable file"):
            runtime.select_node(tree, {"node": str(self.root / "b24")}, {"PATH": ""})


class PinSafetyAndSelection(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        GIT_AUTHOR_NAME="Test", GIT_AUTHOR_EMAIL="test@example.invalid",
                        GIT_COMMITTER_NAME="Test", GIT_COMMITTER_EMAIL="test@example.invalid")
        self.git("init", "-q", "-b", "main")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, env=self.env, text=True).strip()

    def commit(self, msg="c"):
        self.git("add", "-A")
        self.git("commit", "-qm", msg)
        return self.git("rev-parse", "HEAD")

    def test_symlinks_and_special_files_match_between_directory_and_commit_reads(self):
        outside = self.root / "outside"
        outside.write_text("24.21.0\n", encoding="utf-8")
        (self.repo / "sub").mkdir()
        (self.repo / "sub" / "ver").write_text("24.21.0\n", encoding="utf-8")
        (self.repo / ".node-version").symlink_to("sub/ver")
        (self.repo / ".nvmrc").symlink_to(".node-version")
        (self.repo / "package.json").symlink_to(outside)  # ignored without reading outside
        sha = self.commit("valid-links")
        expected = (None, (".node-version", ((24, 21, 0), None, "v24.21.0")))
        self.assertEqual(runtime.read_pin(self.repo, self.repo), expected)
        self.assertEqual(runtime.read_pin(self.repo, sha), expected)

        for label, setup, pattern in (
            ("escape", lambda: (self.repo / ".node-version").symlink_to(outside), r"outside the checkout"),
            ("rel-escape", lambda: (self.repo / ".node-version").symlink_to("../outside"), r"outside the checkout"),
            ("dangling", lambda: (self.repo / ".node-version").symlink_to("missing"), r"dangling symlink"),
            ("loop", lambda: ((self.repo / ".node-version").symlink_to(".nvmrc"),
                              (self.repo / ".nvmrc").symlink_to(".node-version")), r"loop|levels|too many"),
        ):
            with self.subTest(label=label):
                for name in (".node-version", ".nvmrc"):
                    p = self.repo / name
                    if os.path.lexists(p):
                        p.unlink()
                setup()
                sha = self.commit(label)
                with self.assertRaisesRegex(ValueError, pattern):
                    runtime.read_pin(self.repo, self.repo)
                with self.assertRaisesRegex(ValueError, pattern):
                    runtime.read_pin(self.repo, sha)

        for name in (".node-version", ".nvmrc"):
            if os.path.lexists(self.repo / name):
                (self.repo / name).unlink()
        (self.repo / ".node-version").mkdir()
        with self.assertRaisesRegex(ValueError, r"not a regular file"):
            runtime.read_pin(self.repo, self.repo)
        (self.repo / ".node-version").rmdir()
        os.mkfifo(self.repo / ".node-version")
        with self.assertRaisesRegex(ValueError, r"not a regular file"):
            runtime.read_pin(self.repo, self.repo)

    def test_selection_skips_relative_and_broken_entries_and_avoids_shadowing(self):
        (self.repo / ".node-version").write_text("24.21.0\n", encoding="utf-8")
        # A planted ./node inside the repo must never run even when PATH holds "" or ".".
        planted_mark = self.root / "planted-ran"
        make_node(self.repo, "v24.21.0", body=f"#!/bin/sh\ntouch {shlex.quote(str(planted_mark))}\necho v24.21.0\n")
        broken = self.root / "broken"
        make_node(broken, "", body="#!/bin/sh\nexit 1\n")
        v26 = self.root / "v26"
        make_node(v26, "v26.13.0")
        venv_bin = self.root / "venv" / "bin"
        make_node(venv_bin, "", name="python3", body="#!/bin/sh\necho venv-py\n")
        shared = self.root / "shared"
        make_node(shared, "v24.21.0")
        make_node(shared, "", name="npm", body="#!/bin/sh\necho shared-npm\n")
        make_node(shared, "", name="python3", body="#!/bin/sh\necho shared-py\n")
        fakebin = self.root / "fakebin"
        make_node(fakebin, "", name="gh", body="#!/bin/sh\necho fake-gh\n")

        with self.assertRaisesRegex(ValueError, r"no node executable"):
            runtime.select_node(self.repo, None, {"PATH": f":{os.curdir}"})
        self.assertFalse(planted_mark.exists())

        with self.assertRaisesRegex(ValueError, r"exited 1.*also saw v26\.13\.0"):
            runtime.select_node(self.repo, None, {"PATH": os.pathsep.join(map(str, (broken, v26)))})

        # Dedicated bin dir moves before first node without creating .ceo/node shim dir.
        clean24 = self.root / "clean24"
        make_node(clean24, "v24.21.0")
        out = runtime.node_env(self.repo, self.repo, None,
                               {"PATH": os.pathsep.join(map(str, (fakebin, v26, clean24)))})
        self.assertEqual(out["PATH"].split(os.pathsep), [str(fakebin), str(clean24), str(v26)])
        self.assertFalse((self.repo / ".ceo" / "node").exists())

        # Shared bin dir containing python3 uses shim dir so venv python3 is not shadowed.
        out = runtime.node_env(self.repo, self.repo, None,
                               {"PATH": os.pathsep.join(map(str, (fakebin, broken, v26, venv_bin, shared)))})
        self.assertEqual(subprocess.check_output(["node", "--version"], env=out, text=True).strip(), "v24.21.0")
        self.assertEqual(subprocess.check_output(["npm"], env=out, text=True).strip(), "shared-npm")
        self.assertEqual(subprocess.check_output(["python3"], env=out, text=True).strip(), "venv-py")
        self.assertEqual(subprocess.check_output(["gh"], env=out, text=True).strip(), "fake-gh")
        self.assertFalse(planted_mark.exists())

        # Explicit executable whose basename is not `node` gets a shim and no trailing PATH colon.
        custom = make_node(self.root / "custom", "v24.21.0", name="node24")
        out = runtime.node_env(self.repo, self.repo, {"node": str(custom)}, {})
        self.assertNotIn(os.pathsep, out["PATH"])
        self.assertEqual(subprocess.check_output(["node", "--version"], env=out, text=True).strip(), "v24.21.0")

    def test_place_node_precedes_relative_and_empty_path_entries_without_shadowing(self):
        c24, sh, fb, lk = (self.root / n for n in ("clean24", "shared", "fakebin", "linked"))
        n24, sh_n = make_node(c24, "v24.21.0"), make_node(sh, "v24.21.0")
        make_node(sh, "", name="python3", body="#!/bin/sh\necho shared-py\n")
        make_node(fb, "", name="gh", body="#!/bin/sh\necho fake-gh\n")
        make_node(self.repo / "toolchain" / "bin", "v26.13.0")
        make_node(self.repo / "toolchain" / "bin", "", name="python3", body="#!/bin/sh\necho local-py\n")
        cache, join = self.repo / ".ceo" / "node", os.pathsep.join
        for parts, want in (
            (("toolchain/bin", str(c24)), [str(c24), "toolchain/bin"]),
            ((str(fb), "toolchain/bin", str(c24)), [str(fb), str(c24), "toolchain/bin"]),
            (("", str(c24)), [str(c24), ""]),
            ((str(fb), "", str(c24)), [str(fb), str(c24), ""]),
            ((".", str(c24)), [str(c24), "."]),
            ((str(c24), "toolchain/bin"), [str(c24), "toolchain/bin"]),
        ):
            self.assertEqual(runtime.place_node(join(parts), str(n24), cache).split(os.pathsep), want, parts)
        self.assertFalse(cache.exists())
        lk.mkdir()
        (lk / "node").symlink_to(n24)
        make_node(lk, "", name="python3", body="#!/bin/sh\necho linked-py\n")
        cwd = os.getcwd()
        os.chdir(self.repo)
        try:
            rel_p = runtime.place_node(join(("toolchain/bin", str(sh))), str(sh_n), Path(".ceo/node"))
        finally:
            os.chdir(cwd)
        self.assertTrue(os.path.isabs(rel_p.split(os.pathsep)[0]), rel_p)
        for p in (rel_p, runtime.place_node(join(("toolchain/bin", str(lk))), str(n24), cache)):
            self.assertEqual(subprocess.check_output(["node", "--version"], cwd=self.repo, env={"PATH": p}, text=True).strip(), "v24.21.0")
            self.assertEqual(subprocess.check_output(["python3"], cwd=self.repo, env={"PATH": p}, text=True).strip(), "local-py")


class KernelNodeSelection(DoorCase):
    def setUp(self):
        super().setUp()
        self.nodes = {major: make_node(self.tmp / f"node-{major}" / "bin", f"v{major}.0.0").parent
                      for major in (22, 24, 26)}
        self.base_path = self.env["PATH"]

    def path_env(self, *majors, extra=()):
        parts = [*(self.nodes[m] for m in majors), *extra, self.base_path]
        return {**self.env, "PATH": os.pathsep.join(map(str, parts))}

    def write_stub(self):
        self.stub.write_text('''import json, subprocess, sys
from datetime import datetime, timedelta
from pathlib import Path
sys.stdin.read()
version = subprocess.check_output(["node", "--version"], text=True).strip()
role, marker = sys.argv[1:3]
Path(marker).write_text(version + "\\n")
if role == "build":
    if len(sys.argv) > 3:
        Path(".node-version").write_text(sys.argv[3] + "\\n")
        subprocess.run(["git", "add", ".node-version"], check=True)
    Path("built").write_text(version + "\\n")
    subprocess.run(["git", "add", "built"], check=True)
    subprocess.run(["git", "commit", "-qm", "build"], check=True)
elif role == "review":
    finding = [{"claim": "check node", "command": sys.argv[3]}] if len(sys.argv) > 3 else []
    Path("REVIEW.json").write_text(json.dumps({"summary": version, "findings": finding}))
elif role == "night":
    Path("../NIGHT.json").write_text(json.dumps({
        "summary": version,
        "findings": [{"claim": "night node", "command": sys.argv[3]}],
        "ideas": [],
    }))
''', encoding="utf-8")

    def test_refuses_worker_review_replay_and_door_when_pinned_node_is_absent_and_succeeds_when_present(self):
        self.write_stub()
        (self.repo / ".node-version").write_text("24.0.0\n", encoding="utf-8")
        dry_seen, done_seen = self.tmp / "dry", self.tmp / "done"
        worker_seen, review_seen, gate_seen = self.tmp / "worker", self.tmp / "review", self.tmp / "gate"
        block = (f'v=$(node --version)\n'
                 f'if test -f built; then printf "%s\\n" "$v" > {shlex.quote(str(done_seen))}; test "$v" = "v24.0.0"; '
                 f'else printf "%s\\n" "$v" > {shlex.quote(str(dry_seen))}; exit 1; fi')
        self.gate(f'v=$(node --version)\nprintf "%s\\n" "$v" > {shlex.quote(str(gate_seen))}\ntest "$v" = "v24.0.0"')
        slug = "010-node"
        self.commit_order(f"{slug}.md", order_text(block))
        main_before = self.main()

        # Worker refused before worktree or result exists when only v26 is on PATH.
        bad_run = self.ceo("run", f"orders/{slug}.md", "--worker", self.model("build", str(worker_seen)),
                           "--timeout=20", env=self.path_env(26))
        self.assertEqual(bad_run.returncode, 2, bad_run.stdout + bad_run.stderr)
        for token in ("node", "v24.0.0", "v26.0.0"):
            self.assertIn(token, bad_run.stderr.lower() if token == "node" else bad_run.stderr)
        self.assertFalse(worker_seen.exists())
        self.assertFalse((self.repo / ".ceo" / "wt" / slug).exists())
        self.assertFalse((self.run_dir(slug) / "result.json").exists())
        self.assertEqual(self.main(), main_before)

        # Login probe is not poisoned by a missing project Node.
        config = (self.repo / "ceo.toml").read_text()  # setUp's, with load_cap = 0: host load never refuses
        with patch.dict(os.environ, self.path_env(26), clear=True):
            self.assertEqual(ceo_agents.probe(self.repo, "echo ok"), None)
            (self.repo / "ceo.toml").write_text('disk_floor_gb = 0\nram_floor_gb = 0\n[isolation]\necho = ""\n')
            self.assertEqual(ceo_agents.probe(self.repo, "echo ok"), "")
        (self.repo / "ceo.toml").write_text(config)

        # VIRTUAL_ENV holding the only matching Node is refused before creating a worktree.
        venv_root = self.nodes[24].parent
        venv_env = {**self.path_env(24, 26), "VIRTUAL_ENV": str(venv_root)}
        bad_venv = self.ceo("run", f"orders/{slug}.md", "--worker", self.model("build", str(worker_seen)),
                            "--timeout=20", env=venv_env)
        self.assertEqual(bad_venv.returncode, 2, bad_venv.stdout + bad_venv.stderr)
        self.assertFalse((self.repo / ".ceo" / "wt" / slug).exists())

        # With v26 ahead of v24, dry-run, worker and post-worker done-when all select v24.0.0.
        ok_run = self.ceo("run", f"orders/{slug}.md", "--worker", self.model("build", str(worker_seen)),
                          "--timeout=20", env=self.path_env(26, 24))
        self.assertEqual(ok_run.returncode, 0, ok_run.stdout + ok_run.stderr)
        for seen in (dry_seen, worker_seen, done_seen):
            self.assertEqual(seen.read_text().strip(), "v24.0.0", seen.name)

        # Reviewer refused before creating review.json when only v26 is on PATH.
        bad_rev = self.ceo("review", f"orders/{slug}.md", "--reviewer", self.model("review", str(review_seen)),
                           "--timeout=20", env=self.path_env(26))
        self.assertEqual(bad_rev.returncode, 2, bad_rev.stdout + bad_rev.stderr)
        self.assertIn("v24.0.0", bad_rev.stderr)
        self.assertIn("v26.0.0", bad_rev.stderr)
        self.assertFalse(review_seen.exists())
        self.assertFalse((self.run_dir(slug) / "review.json").exists())

        # Replay box also refuses a missing pinned Node without counting findings.
        copy = self.tmp / "replay-copy"
        copy.mkdir()
        (copy / "REVIEW.json").write_text(json.dumps({
            "summary": "x", "findings": [{"claim": "c", "command": "node --version"}]}))
        rec = dict(commit=self.read(slug)["head"], verdict="blocked", findings=[], survivors=[])
        with patch.dict(os.environ, self.path_env(26), clear=True), \
                tempfile.TemporaryFile() as log, tempfile.TemporaryFile() as lock:
            why = ceo_review.judge(rec, self.repo, copy, log, lock.fileno(), 15)
        self.assertTrue(why.startswith(ceo_review.NO_REPLAY), why)
        self.assertIn("v24.0.0", why)
        self.assertIn("v26.0.0", why)
        self.assertEqual(rec["findings"], [])

        # Reviewer with v26 ahead of v24 runs both review and finding replay under v24.0.0.
        can_box = replay_box.starts(self.repo / ".ceo")
        cmd_args = ['test "$(node --version)" = v24.0.0'] if can_box else []
        ok_rev = self.ceo("review", f"orders/{slug}.md", "--reviewer",
                          self.model("review", str(review_seen), *cmd_args),
                          "--timeout=20", env=self.path_env(26, 24))
        self.assertEqual(ok_rev.returncode, 0, ok_rev.stdout + ok_rev.stderr)
        self.assertEqual(review_seen.read_text().strip(), "v24.0.0")
        self.assertEqual(self.read(slug, "review.json")["verdict"], "survives")
        if can_box:
            self.assertEqual([(f["exit"], f["counts"]) for f in self.read(slug, "review.json")["findings"]], [(0, False)])
        mac = replay_box.macos(self.repo, (str(self.nodes[24].parent),))
        self.assertTrue(any(str(self.nodes[24].parent) in arg for arg in mac))

        # Door deferred (exit 2, no door_failures, main unchanged) when only v22 is on PATH.
        bad_door = self.door(env=self.path_env(22))
        self.assertEqual(bad_door.returncode, 2, bad_door.stdout + bad_door.stderr)
        diag = bad_door.stdout + (self.run_dir(slug) / "door.log").read_text()
        self.assertIn("v24.0.0", diag)
        self.assertIn("v22.0.0", diag)
        self.assertFalse(gate_seen.exists())
        self.assertFalse(self.read(slug).get("door_failures"))
        self.assertEqual(self.main(), main_before)

        # Door selects v24 behind v22 and merges cleanly.
        ok_door = self.door(env=self.path_env(22, 24))
        self.assertEqual(ok_door.returncode, 0, ok_door.stdout + ok_door.stderr)
        self.assertEqual(gate_seen.read_text().strip(), "v24.0.0")
        self.assertTrue(self.read(slug).get("cleared"))
        self.assertNotEqual(self.main(), main_before)

    def test_worker_bumping_node_pin_re_resolves_for_completion_checks_and_recovery_leaves_missing_alone(self):
        self.write_stub()
        (self.repo / ".node-version").write_text("22.0.0\n", encoding="utf-8")
        worker_seen, done_seen = self.tmp / "w2", self.tmp / "d2"
        block = (f'test -f built || exit 1\n'
                 f'v=$(node --version)\nprintf "%s\\n" "$v" > {shlex.quote(str(done_seen))}\ntest "$v" = "v24.0.0"')
        self.commit_order("020-bump.md", order_text(block))
        done = self.ceo("run", "orders/020-bump.md", "--worker", self.model("build", str(worker_seen), "24.0.0"),
                        "--timeout=20", env=self.path_env(26, 22, 24))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(worker_seen.read_text().strip(), "v22.0.0")
        self.assertEqual(done_seen.read_text().strip(), "v24.0.0")

        # Worker bumping pin to an unavailable version blocks instead of running done-when on wrong Node.
        bad_done = self.tmp / "d3"
        self.commit_order("021-missing.md", order_text(f'test -f built || exit 1\ntouch {shlex.quote(str(bad_done))}'))
        blocked = self.ceo("run", "orders/021-missing.md", "--worker", self.model("build", str(worker_seen), "99.0.0"),
                           "--timeout=20", env=self.path_env(22))
        self.assertEqual(blocked.returncode, 2, blocked.stdout + blocked.stderr)
        self.assertEqual(self.read("021-missing")["state"], "blocked")
        self.assertIn("v99.0.0", self.read("021-missing")["reason"])
        self.assertFalse(bad_done.exists())

        # Recovery leaves a cut-off worktree alone when its pinned Node is absent.
        (self.run_dir("020-bump") / "result.json").unlink()
        meta = json.loads((self.repo / ".ceo" / "locks" / "020-bump.json").read_text())
        with patch.dict(os.environ, self.path_env(22), clear=True), tempfile.TemporaryFile() as lock:
            outcome = ceo_run.settle(self.repo, "020-bump", meta, lock.fileno(), 20)
        self.assertIn("left alone:", outcome)
        self.assertIn("v24.0.0", outcome)
        self.assertTrue((self.repo / ".ceo" / "wt" / "020-bump").is_dir())

    def test_ceo_toml_explicit_path_works_without_pin_files_or_path_entry(self):
        self.write_stub()
        off_path = make_node(self.tmp / "pinned" / "bin", "v24.0.0")
        (self.repo / "ceo.toml").write_text(f'disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\nnode = {json.dumps(str(off_path))}\n')
        w, r, g = self.tmp / "cw", self.tmp / "cr", self.tmp / "cg"
        self.gate(f'node --version > {shlex.quote(str(g))}')
        self.commit_order("030-toml.md", order_text('test -f built && test "$(node --version)" = v24.0.0'))
        self.assertEqual(self.ceo("run", "orders/030-toml.md", "--worker", self.model("build", str(w)),
                                  "--timeout=20", env=self.path_env(26)).returncode, 0)
        self.assertEqual(self.ceo("review", "orders/030-toml.md", "--reviewer", self.model("review", str(r)),
                                  "--timeout=20", env=self.path_env(26)).returncode, 0)
        self.assertEqual(self.door(env=self.path_env(22)).returncode, 0)
        self.assertEqual([p.read_text().strip() for p in (w, r, g)], ["v24.0.0"] * 3)

    def test_night_selects_pinned_node_and_refuses_when_absent(self):
        self.write_stub()
        (self.repo / ".node-version").write_text("24.0.0\n", encoding="utf-8")
        seen_test, seen_model, seen_replay = self.tmp / "nt", self.tmp / "nm", self.tmp / "nr"
        self.gate(f'node --version > {shlex.quote(str(seen_test))}')
        now_local = datetime.now()
        win = f"{now_local - timedelta(hours=1):%H:%M}-{now_local + timedelta(hours=1):%H:%M}"
        (self.repo / "ceo.toml").write_text(f'disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\nnight = "{win}"\n')
        self.commit_all("night-pin")
        replay_cmd = f'node --version > {shlex.quote(str(seen_replay))} && exit 0'
        bad = self.ceo("night", "--model", self.model("night", str(seen_model), replay_cmd),
                       "--timeout=20", env=self.path_env(22))
        self.assertEqual(bad.returncode, 2, bad.stdout + bad.stderr)
        self.assertIn("v24.0.0", bad.stderr)
        self.assertIn("v22.0.0", bad.stderr)
        self.assertFalse(seen_test.exists())
        self.assertFalse(seen_model.exists())
        for folder in (self.repo / ".ceo" / "night").iterdir():
            for child in folder.rglob("*"):
                if child.is_file():
                    child.unlink()
            for child in sorted(folder.rglob("*"), reverse=True):
                child.rmdir()
            folder.rmdir()
        ok = self.ceo("night", "--model", self.model("night", str(seen_model), replay_cmd),
                      "--timeout=20", env=self.path_env(26, 24))
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        self.assertEqual([p.read_text().strip() for p in (seen_test, seen_model, seen_replay)], ["v24.0.0"] * 3)

    def test_relative_and_empty_path_entries_cannot_bypass_pinned_node(self):
        self.write_stub()
        planted, join = self.tmp / "planted-rel", os.pathsep.join
        trap = lambda v: f"#!/bin/sh\ntouch {shlex.quote(str(planted))}\nprintf '%s\\n' '{v}'\n"
        # Relative-only Node claiming the pin is refused before starting or executing the script.
        (self.repo / ".node-version").write_text("24.99.99\n", encoding="utf-8")
        make_node(self.repo / "toolchain" / "bin", "v24.99.99", body=trap("v24.99.99"))
        self.commit_order("039-rel-only.md", order_text("test -f built"))
        refused = self.ceo("run", "orders/039-rel-only.md", "--worker", self.model("build", str(self.tmp / "rw0")),
                           "--timeout=20", env={**self.env, "PATH": join(("toolchain/bin", self.base_path))})
        self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
        self.assertIn("v24.99.99", refused.stderr)
        self.assertFalse((self.tmp / "rw0").exists() or (self.repo / ".ceo" / "wt" / "039-rel-only").exists())

        # Relative, empty (cwd), mixed wrong-absolute, and off-PATH ceo.toml cases all pick v24.0.0.
        (self.repo / ".node-version").write_text("24.0.0\n", encoding="utf-8")
        for folder in (self.repo / "toolchain" / "bin", self.repo, self.repo / "sub" / "toolchain" / "bin"):
            make_node(folder, "v26.0.0", body=trap("v26.0.0"))
        gate_seen, r = self.tmp / "rel-gate", self.tmp / "rr1"
        self.gate(f'node --version > {shlex.quote(str(gate_seen))}\ntest "$(node --version)" = v24.0.0')
        check = 'test -f built && test "$(node --version)" = v24.0.0 && test "$(cd sub && node --version)" = v24.0.0'
        off_node = make_node(self.tmp / "off24" / "bin", "v24.0.0")
        env_rel = {**self.env, "PATH": join(("toolchain/bin", str(self.nodes[24]), self.base_path))}
        for slug, parts, conf in (
            ("040-rel", ("toolchain/bin", str(self.nodes[24]), self.base_path), ""),
            ("041-empty", ("", str(self.nodes[24]), self.base_path), ""),
            ("042-mixed", ("toolchain/bin", str(self.nodes[26]), str(self.nodes[24]), self.base_path), ""),
            ("043-toml-rel", ("toolchain/bin", str(self.nodes[26]), self.base_path), f"node = {json.dumps(str(off_node))}\n"),
        ):
            (self.repo / "ceo.toml").write_text(f"disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\n{conf}")
            self.commit_order(f"{slug}.md", order_text(check))
            w = self.tmp / f"w-{slug}"
            res = self.ceo("run", f"orders/{slug}.md", "--worker", self.model("build", str(w)),
                           "--timeout=20", env={**self.env, "PATH": join(parts)})
            self.assertEqual(res.returncode, 0, slug + ": " + res.stdout + res.stderr)
            self.assertEqual(w.read_text().strip(), "v24.0.0", slug)
        (self.repo / "ceo.toml").write_text("disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\n")
        rev = self.ceo("review", "orders/040-rel.md", "--reviewer", self.model("review", str(r)), "--timeout=20", env=env_rel)
        self.assertEqual(rev.returncode, 0, rev.stdout + rev.stderr)
        door = self.door(env=env_rel)
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        self.assertEqual([r.read_text().strip(), gate_seen.read_text().strip()], ["v24.0.0", "v24.0.0"])
        self.assertFalse(planted.exists())


if __name__ == "__main__":
    unittest.main()
