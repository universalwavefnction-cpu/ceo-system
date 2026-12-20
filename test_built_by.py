"""The run record names the model that really built it: $CEO_BUILT_BY, else stream-json init, else null."""
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ceo_run
import ceo_workspace
import test_ceo

WORKER = r'''
import json, os, subprocess, sys
mode = sys.argv[1]
sys.stdin.buffer.read()
if mode in ("stream", "wrapper"):
    print(json.dumps({"type": "system", "subtype": "init", "cwd": os.getcwd(), "model": "claude-opus-5-5"}, separators=(",", ":")), flush=True)
if mode == "wrapper":
    open(os.environ["CEO_BUILT_BY"], "w").write("opus at high, standing in for gemini-4-neon-high\n")
open("built", "w").write("built\n")
subprocess.run(["git", "add", "built"], check=True)
subprocess.run(["git", "commit", "-qm", "build"], check=True)
'''


class BuiltBy(test_ceo.CeoRun):
    def built(self, name, mode, done_when="test -f built", env=None):
        self.commit_order(f"{name}.md", test_ceo.order_text(done_when))
        worker = self.tmp / "worker.py"
        worker.write_text(WORKER)
        run = subprocess.run([sys.executable, str(test_ceo.CEO), "run", str(self.repo / "orders" / f"{name}.md"), "--worker",
                              shlex.join([sys.executable, str(worker), mode])], cwd=self.repo, env=env or self.env,
                             capture_output=True, encoding="utf-8", timeout=120)
        self.assertEqual(run.returncode, 0, run.stderr)
        return self.result(name)

    def test_the_run_record_names_the_model_that_really_built_it(self):
        said = {mode: self.built(f"01{n}-{mode}", mode) for n, mode in enumerate(("stream", "wrapper", "silent"))}
        self.assertEqual({mode: (r["state"], r.get("built_by", "no key")) for mode, r in said.items()},
                         {"stream": ("done", "claude-opus-5-5"),
                          "wrapper": ("done", "opus at high, standing in for gemini-4-neon-high"),
                          "silent": ("done", None)},
                         "the run record does not name who really built it, or names the label")
        self.assertTrue(all(r["worker"].endswith(mode) for mode, r in said.items()),
                        "the worker's command is no longer recorded")
        self.assertFalse((self.repo / ".ceo" / "runs" / "010-stream" / "built-by").exists(),
                         "a stream run left a built-by")

    def test_stale_built_by_is_removed_on_retry_and_done_when_never_sees_ceo_built_by(self):
        self.commit_order("020-retry.md", test_ceo.order_text('test -z "${CEO_BUILT_BY:-}" && test -f built'))
        retry_worker = self.tmp / "retry_worker.py"
        retry_worker.write_text('import os, sys\nsys.stdin.buffer.read()\n'
                                'open(os.environ["CEO_BUILT_BY"], "w").write("stale-model\\n")\nsys.exit(1)\n')
        env = {**self.env, "CEO_BUILT_BY": str(self.tmp / "outer-built-by")}
        first = subprocess.run([sys.executable, str(test_ceo.CEO), "run", str(self.repo / "orders" / "020-retry.md"),
                                "--worker", shlex.join([sys.executable, str(retry_worker)])],
                               cwd=self.repo, env=env, capture_output=True, encoding="utf-8", timeout=120)
        self.assertEqual(first.returncode, 2, first.stderr)
        stale = self.repo / ".ceo" / "runs" / "020-retry" / "built-by"
        self.assertEqual((self.result("020-retry")["state"], self.result("020-retry")["built_by"]), ("retry", "stale-model"))
        self.assertTrue(stale.is_file())
        worker = self.tmp / "worker.py"
        worker.write_text(WORKER)
        second = subprocess.run([sys.executable, str(test_ceo.CEO), "run", str(self.repo / "orders" / "020-retry.md"),
                                 "--worker", shlex.join([sys.executable, str(worker), "stream"])],
                                cwd=self.repo, env=env, capture_output=True, encoding="utf-8", timeout=120)
        self.assertEqual(second.returncode, 0, second.stderr)
        result = self.result("020-retry")
        self.assertEqual((result["state"], result["built_by"]), ("done", "claude-opus-5-5"))
        self.assertFalse(stale.exists())
        self.assertFalse((self.tmp / "outer-built-by").exists())

    def test_run_whose_worker_never_starts_records_no_built_by_key(self):
        self.commit_order("030-already.md", test_ceo.order_text("true"))
        already = subprocess.run([sys.executable, str(test_ceo.CEO), "run", str(self.repo / "orders" / "030-already.md"),
                                  "--worker", shlex.join([sys.executable, str(self.stub), "build"])],
                                 cwd=self.repo, env=self.env, capture_output=True, encoding="utf-8", timeout=120)
        self.assertEqual(already.returncode, 2, already.stderr)
        self.assertNotIn("built_by", self.result("030-already"))
        self.commit_order("031-missing.md", test_ceo.order_text("test -f built"))
        missing = subprocess.run([sys.executable, str(test_ceo.CEO), "run", str(self.repo / "orders" / "031-missing.md"),
                                  "--worker", str(self.tmp / "no-such-worker")], cwd=self.repo, env=self.env,
                                 capture_output=True, encoding="utf-8", timeout=120)
        self.assertEqual(missing.returncode, 2, missing.stderr)
        self.assertNotIn("built_by", self.result("031-missing"))

    def test_recovered_done_run_records_built_by(self):
        slug = "040-recovered"
        self.commit_order(f"{slug}.md", test_ceo.order_text("test -f built"))
        wt = self.repo / ".ceo" / "wt" / slug
        run_dir = self.repo / ".ceo" / "runs" / slug
        run_dir.mkdir(parents=True)
        self.git("worktree", "add", "--no-track", "-b", f"order/{slug}", str(wt), "main")
        (wt / "built").write_text("built\n")
        subprocess.run(["git", "add", "built"], cwd=wt, env=self.env, check=True)
        subprocess.run(["git", "commit", "-qm", "build"], cwd=wt, env=self.env, check=True)
        (run_dir / "worker.log").write_text(
            "== ceo 2026-12-10T00:00:00Z: worker starts: stub\n"
            '{"type":"system","subtype":"init","model":"claude-opus-5-5"}\n'
        )
        lock = ceo_run.claim(self.repo / ".ceo" / "locks" / f"{slug}.run")
        self.addCleanup(os.close, lock)
        meta = {"order": f"orders/{slug}.md", "title": "An order", "started": "2026-12-10T00:00:00Z",
                "done_when": "test -f built", "worker": "stub", "base": self.git("rev-parse", "main").strip()}
        self.assertIn("done", ceo_run.settle(self.repo, slug, meta, lock, 60))
        self.assertEqual(self.result(slug)["built_by"], "claude-opus-5-5")

    def test_dry_run_never_inherits_ceo_built_by_even_when_keep_env_names_it(self):
        (self.repo / "ceo.toml").write_text('load_cap = 0\nkeep_env = "CEO_BUILT_BY ORDINARY"\n', encoding="utf-8")
        self.git("add", "ceo.toml")
        self.git("commit", "-qm", "keep env")
        env = {**self.env, "CEO_BUILT_BY": str(self.tmp / "outer-built-by"), "ORDINARY": "kept"}
        result = self.built(
            "050-dry-env", "silent",
            done_when='echo "seen=${CEO_BUILT_BY-unset} ord=${ORDINARY-unset}"; test -z "${CEO_BUILT_BY:-}" && test -f built',
            env=env,
        )
        self.assertEqual((result["state"], result["built_by"]), ("done", None))
        self.assertIn("seen=unset ord=kept", result["dry_run"]["output"])
        self.assertFalse((self.tmp / "outer-built-by").exists())


class BuiltByRules(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.tmp = Path(scratch.name).resolve()

    def test_file_and_stream_rules(self):
        init = '{"type":"system","subtype":"init","model":"claude-opus-5-5"}\n'
        path = self.tmp / "built-by"
        for content, want in (
            ("x\n", "x"),
            ("a" * 100 + "\n", "a" * 100),
            ("  opus at high  \r\n", "opus at high"),
            (" " + "x" * 98 + " \n", "x" * 98),
            ("gemini-4-neon-high", "gemini-4-neon-high"),
        ):
            path.write_bytes(content.encode("utf-8"))
            self.assertEqual(ceo_run.built_by(path, init), want, repr(content))
        for bad in ("", "\n", "   \n", "a\nb\n", "a\n\n", "a" * 101 + "\n", " " + "x" * 100 + "\n",
                    "x" * 100 + " \r\n", " " * 50 + "x" + " " * 50 + "\n", "a\x00b\n",
                    "a\tb\n", "\ta\n", "\x0bx\n", "\x0cx\n", "a\rb\n", "a\r", "a\x1b[31mb\n", "a\x7fb\n",
                    "a\x85b\n", "a\u2028b\n", "a\u2029b\n", " " * 5000 + "a\n"):
            path.write_bytes(bad.encode("utf-8"))
            self.assertEqual(ceo_run.built_by(path, init), "claude-opus-5-5", repr(bad))
        path.write_bytes(b"\xff\xfe\n")
        self.assertEqual(ceo_run.built_by(path, init), "claude-opus-5-5")
        self.assertEqual(ceo_run.built_by(self.tmp, init), "claude-opus-5-5")
        self.assertEqual(ceo_run.built_by(None, init), "claude-opus-5-5")
        log = "\n".join([
            "plain text",
            '{"type":"system","subtype":"init" bad json',
            '{"type":"system_other","subtype":"init","model":"wrong"}',
            '{"type":"system","subtype":"other","model":"wrong"}',
            '{"type":"system","subtype":"init","model":123}',
            '{"type":"system","subtype":"init","model":null}',
            '{"type":"system","subtype":"init"}',
            '{"type":"system","subtype":"init","model":"first-model"}',
            '{"type":"system","subtype":"init","model":"second-model"}',
        ])
        self.assertEqual(ceo_run.built_by(self.tmp / "absent", log), "first-model")
        self.assertIsNone(ceo_run.built_by(self.tmp / "absent", "plain text\n"))
        self.assertIsNone(ceo_run.built_by(self.tmp / "absent", None))

    def test_done_when_environments_always_strip_ceo_built_by(self):
        (self.tmp / "ceo.toml").write_text('keep_env = "CEO_BUILT_BY ORDINARY"\n', encoding="utf-8")
        with patch.dict(os.environ, {"CEO_BUILT_BY": "outer-run-marker", "ORDINARY": "kept"}):
            dry = ceo_workspace.dry_environment(self.tmp)
            checked = ceo_workspace.check_environment()
        self.assertNotIn("CEO_BUILT_BY", dry)
        self.assertEqual(dry.get("ORDINARY"), "kept")
        self.assertNotIn("CEO_BUILT_BY", checked)
        explicit = ceo_workspace.check_environment({"CEO_BUILT_BY": "explicit", "ORDINARY": "kept"})
        self.assertEqual(explicit, {"ORDINARY": "kept"})

    def test_first_string_init_model_wins_even_when_empty_or_blank(self):
        for model in ("", "   "):
            text = "\n".join([
                '{"type":"system","subtype":"init","model":null}',
                json.dumps({"type": "system", "subtype": "init", "model": model}, separators=(",", ":")),
                '{"type":"system","subtype":"init","model":"later-model"}',
            ])
            self.assertEqual(ceo_run.built_by(None, text), model, repr(model))
        overlong = self.tmp / "overlong-built-by"
        overlong.write_text(" " + "x" * 100 + "\n", encoding="utf-8")
        self.assertEqual(
            ceo_run.built_by(overlong, '{"type":"system","subtype":"init","model":""}\n'
                                       '{"type":"system","subtype":"init","model":"later-model"}\n'),
            "",
        )


def load_tests(loader, tests, pattern):  # only this file's own tests, not those BuiltBy inherits
    return unittest.TestSuite(cls(name) for cls in (BuiltBy, BuiltByRules)
                              for name in sorted(vars(cls)) if name.startswith("test_"))


if __name__ == "__main__":
    unittest.main()
