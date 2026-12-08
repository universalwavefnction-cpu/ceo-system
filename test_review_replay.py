"""Finding commands run in fresh copies, without access to the caller's files or environment."""
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ceo_agents
import ceo_review as review
import test_ceo


class Replay(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.repo, self.home = self.root / "repo", self.root / "outside"
        self.repo.mkdir()
        self.home.mkdir()
        env = dict(PATH=os.defpath, HOME=str(self.home), GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="core.hooksPath",
                   GIT_CONFIG_VALUE_0=os.devnull, GIT_TEMPLATE_DIR=str(self.home),
                   GIT_AUTHOR_NAME="Test", GIT_COMMITTER_NAME="Test", GIT_AUTHOR_EMAIL="t@localhost",
                   GIT_COMMITTER_EMAIL="t@localhost", PYTHONDONTWRITEBYTECODE="1")
        changed = patch.dict(os.environ, env, clear=True)
        changed.start()
        self.addCleanup(changed.stop)
        self.git("init", "-q", "-b", "main")
        (self.repo / "fixture").write_text("inside\n")
        (self.repo / "ceo.toml").write_text("recheck_wait = 0\n")
        (self.home / "private").write_text("outside\n")
        (self.repo / "escape").symlink_to(self.home)
        self.git("add", "--", "fixture", "ceo.toml", "escape")
        self.git("commit", "-qm", "Fixture")
        self.head = self.git("rev-parse", "HEAD")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, capture_output=True, text=True,
                              check=True, timeout=30).stdout.strip()

    def judge(self, *commands, timeout=15, **more):
        copy = self.root / 'copy with "quotes"'
        copy.mkdir()
        (copy / "REVIEW.json").write_text(json.dumps(dict(summary="Checked", findings=[
            dict(claim="Check replay", command=command, **more) for command in commands])))
        record = dict(commit=self.head, verdict="blocked", findings=[], survivors=[])
        with tempfile.TemporaryFile() as log, tempfile.TemporaryFile() as lock:
            why = review.judge(record, self.repo, copy, log, lock.fileno(), timeout)
            log.seek(0)
            output = log.read().decode("utf-8", "replace")
        self.assertFalse(copy.exists())
        self.assertFalse(copy.with_name(copy.name + ".replay").exists())
        self.assertEqual(record["survivors"], [])
        return why, record, output

    def test_a_findings_rule_reaches_its_fix_round_and_a_finding_without_one_still_counts(self):
        stated = "\n  The rule it breaks:\n  Every file must be there."
        for rule, lines in (("Every  file\nmust be there.", stated), ("  ", ""), (7, ""), (None, "")):
            with self.subTest(rule=rule):
                why, record, _ = self.judge("false", rule=rule)
                self.assertEqual((why, record["findings"][0]["counts"]), ("", True))
                self.assertEqual(review.fix_item(record["findings"][0]), "- Check replay: `false`" + lines)

    def test_outside_files_links_and_inherited_environment_are_unavailable(self):
        startup = self.home / "startup"
        startup.write_text('echo STARTUP_RAN\n')
        os.environ.update(GH_TOKEN="synthetic", GITHUB_TOKEN="synthetic", BASH_ENV=str(startup),
                          GH_ENTERPRISE_TOKEN="synthetic", GITHUB_ENTERPRISE_TOKEN="synthetic",
                          SSH_AUTH_SOCK=str(self.home / "agent"), CUSTOM_SECRET="synthetic")
        probe = '''import os
from pathlib import Path
paths = [Path('../outside/private'), Path('escape/private'), Path(%r)]
if os.uname().sysname == 'Darwin':
    paths.append(Path('/System/Volumes/Data') / paths[-1].relative_to('/'))
for path in paths:
    try:
        path.read_text()
    except OSError:
        pass
    else:
        raise AssertionError('outside read succeeded')
    try:
        path.with_name('written').write_text('escaped')
    except OSError:
        pass
    else:
        raise AssertionError('outside write succeeded')
for key in %r:
    assert key not in os.environ, key
print('CONTAINED')
''' % (str(self.home / "private"), ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN",
                                   "GITHUB_ENTERPRISE_TOKEN", "SSH_AUTH_SOCK", "CUSTOM_SECRET", "BASH_ENV"))
        why, record, output = self.judge(shlex.join([sys.executable, "-c", probe]))
        self.assertEqual(why, "", output)
        self.assertEqual([row["exit"] for row in record["findings"]], [0], output)
        self.assertNotIn("\nSTARTUP_RAN\n", output)
        self.assertIn("\nCONTAINED\n", output)
        self.assertFalse((self.home / "written").exists())

    def test_git_python_temporary_files_and_exit_codes_work_in_fresh_copies(self):
        probe = '''import os, tempfile
from pathlib import Path
assert Path('fixture').read_text() == 'inside\\n'
assert not Path('written').exists()
Path('written').write_text('local')
with tempfile.TemporaryFile() as file:
    file.write(b'temporary')
assert Path(os.environ['HOME']).is_relative_to(Path.cwd())
print('CONTROL_OK')
'''
        command = "git show HEAD:fixture && " + shlex.join([sys.executable, "-c", probe])
        why, record, output = self.judge(command, command + "; exit 3", "exit 125")
        self.assertEqual(why, "", output)
        self.assertEqual([row["exit"] for row in record["findings"]], [0, 3, 125], output)
        self.assertEqual(output.splitlines().count("CONTROL_OK"), 2)
        self.assertEqual(record["verdict"], "fails")
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_a_python_linked_from_outside_the_system_trees_is_bound_with_its_real_prefix(self):
        prefix = self.root / "runtime"
        (prefix / "bin").mkdir(parents=True)
        (prefix / "bin" / "python3.99").write_text("")
        link = self.home / ".local" / "bin" / "python3"
        link.parent.mkdir(parents=True)
        link.symlink_to(prefix / "bin" / "python3.99")
        inside = prefix / "bin" / "python3"
        inside.symlink_to("python3.99")
        system = ("/usr", "/bin")
        box = review.replay_box
        with patch.object(box.sys, "base_prefix", str(prefix)):
            for path, expected in ((link, ["--ro-bind", str(prefix), str(prefix), "--symlink",
                                           str(prefix / "bin" / "python3.99"), str(link)]),
                                   (inside, ["--ro-bind", str(prefix), str(prefix)]),
                                   (Path("/usr/bin/python3"), [])):
                with patch.object(box.sys, "executable", str(path)):
                    self.assertEqual(box.interpreter(system), expected, path)

        with patch.object(review.replay_box.sys, "platform", "unsupported"):
            why, record, output = self.judge("echo UNCONFINED")
        self.assertIn("finding replays require", why)
        self.assertEqual(record["verdict"], "blocked")
        self.assertEqual(record["findings"], [])
        self.assertNotIn("\nUNCONFINED\n", output)

    def test_a_node_linked_from_outside_the_system_trees_is_bound_with_its_real_prefix(self):
        prefix = self.root / "node-tree"
        (prefix / "bin").mkdir(parents=True)
        (prefix / "bin" / "node").write_text("")
        link = self.home / "bin" / "node"
        link.parent.mkdir()
        link.symlink_to(prefix / "bin" / "node")
        system, box = ("/usr", "/bin"), review.replay_box
        for path, expected in ((link, ["--ro-bind", str(prefix), str(prefix), "--symlink",
                                       str(prefix / "bin" / "node"), str(link)]),
                               (prefix / "bin" / "node", ["--ro-bind", str(prefix), str(prefix)]),
                               ("/usr/bin/env", []), (None, [])):
            with patch.object(box.shutil, "which", return_value=path and str(path)):
                self.assertEqual(box.node(system), expected, path)

    def test_a_command_the_shell_could_not_start_blocks_the_review_and_counts_no_finding(self):
        for code, command in ((127, "no-such-command-in-the-box"), (126, "/usr")):
            with self.subTest(code=code):
                why, record, output = self.judge("exit 1", command, "exit 1")
                self.assertTrue(why.startswith(review.NO_REPLAY), why)
                self.assertEqual(record["verdict"], "blocked")
                self.assertEqual([(row["exit"], row["counts"]) for row in record["findings"]], [(1, True), (code, False)])
        for code in (0, 2, 125, 128):
            why, record, _ = self.judge(f"exit {code}")
            self.assertEqual((why, record["verdict"]), ("", "survives" if code == 0 else "fails"))

    def test_a_failed_copy_keeps_all_findings_and_prior_replay_results(self):
        clone = review.clone
        commands = ("exit 1", "exit 0", "exit 3")
        for trouble in ("git ran past its 300s clock", "No space left on device"):
            for failed_at in range(len(commands)):
                with self.subTest(trouble=trouble, failed_at=failed_at):
                    def cloning(*args, **kwargs):
                        if attempts.call_count == failed_at + 1:
                            return trouble
                        return clone(*args, **kwargs)
                    with patch.object(review, "clone", side_effect=cloning) as attempts:
                        why, record, _ = self.judge(*commands)
                    self.assertEqual(why, f"no clean copy of the finished commit could be made: {trouble}")
                    self.assertEqual(record["summary"], "Checked")
                    exits = [1, 0, 3][:failed_at] + [None] * (len(commands) - failed_at)
                    self.assertEqual(record["findings"], [
                        dict(claim="Check replay", command=command, exit=code, counts=code not in (0, None))
                        for command, code in zip(commands, exits)])
                    self.assertEqual(record["verdict"], "fails")
                    self.assertEqual(attempts.call_count, failed_at + 1)

    def test_a_sandbox_that_cannot_start_blocks_and_cleans_the_copy(self):
        with patch.object(review.replay_box, "macos", return_value=["/usr/bin/false"]), \
                patch.object(review.replay_box.sys, "platform", "darwin"):
            why, record, output = self.judge("echo UNCONFINED")
        self.assertIn("sandbox could not start", why)
        self.assertEqual(record["verdict"], "blocked")
        self.assertEqual(record["findings"], [])
        self.assertNotIn("\nUNCONFINED\n", output)

    def test_an_unstarted_replay_is_retried_once_the_sandbox_starts_at_most_thrice_a_day(self):
        broken = patch.object(review.replay_box, "prepare", side_effect=OSError("no sandbox"))
        with broken:
            why = self.judge("exit 0")[0]
        path = self.repo / ".ceo" / "runs" / "001-replay" / "review.json"
        path.parent.mkdir(parents=True)
        blocked = dict(order="orders/001-replay.md", verdict="blocked", reason=why)
        path.write_text(json.dumps(blocked))
        with broken:
            ceo_agents.heal(self.repo)
        self.assertEqual(json.loads(path.read_text()), blocked)
        for verdict, used in (("retry", 1), ("retry", 2), ("retry", 3), ("blocked", 3)):
            ceo_agents.heal(self.repo)
            found = json.loads(path.read_text())
            self.assertEqual((found["verdict"], len(found.get("retries", []))), (verdict, used))
            path.write_text(json.dumps({**found, **blocked}))  # its next review met the same fault
        self.assertEqual(list((self.repo / ".ceo").glob(".probe-*")), [])

    def test_git_spawn_errors_keep_the_saved_failed_review_and_all_findings(self):
        runner = '''import errno, subprocess, sys
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
import ceo
start, attempts = subprocess.Popen.__init__, []
def spawn(proc, argv, *args, **kwargs):
    if isinstance(argv, list) and argv[:2] == ['git', 'clone'] and str(argv[-1]).endswith('.replay'):
        attempts.append(True)
        if len(attempts) == int(sys.argv[4]):
            raise BlockingIOError(errno.EAGAIN, 'injected replay Git spawn failure')
    return start(proc, argv, *args, **kwargs)
with patch('ceo_base.process_table', return_value=[]), patch.object(subprocess.Popen, '__init__', spawn):
    code = ceo.main(['review', sys.argv[2], '--reviewer', sys.argv[3], '--timeout', '20'])
assert len(attempts) == int(sys.argv[4])
sys.exit(code)
'''
        self.assert_failed_copy_retains_review(runner, "injected replay Git spawn failure")

    def test_process_listing_errors_after_git_timeout_keep_the_saved_failed_review(self):
        runner = '''import subprocess, sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
import ceo
communicate, run = subprocess.Popen.communicate, subprocess.run
ps = ['ps', '-A', '-o', 'pid=,ppid=,pgid=,stat=']
attempts, injected = [], []
def timed_out(proc, *args, **kwargs):
    argv = proc.args
    if isinstance(argv, list) and argv[:2] == ['git', 'clone'] and Path(argv[-1]).name.endswith('.replay'):
        attempts.append(True)
        if len(attempts) == int(sys.argv[4]):
            injected.append('timeout')
            raise subprocess.TimeoutExpired(argv, kwargs['timeout'])
    return communicate(proc, *args, **kwargs)
def listing(argv, *args, **kwargs):
    if argv == ps and injected == ['timeout']:
        injected.append('ps failed')
        raise subprocess.CalledProcessError(1, argv, stderr='injected process listing failure')
    return run(argv, *args, **kwargs)
with patch.object(subprocess.Popen, 'communicate', timed_out), patch.object(subprocess, 'run', listing):
    code = ceo.main(['review', sys.argv[2], '--reviewer', sys.argv[3], '--timeout', '20'])
assert len(attempts) == int(sys.argv[4])
assert injected == ['timeout', 'ps failed']
sys.exit(code)
'''
        self.assert_failed_copy_retains_review(runner, "returned non-zero exit status 1")

    def assert_failed_copy_retains_review(self, runner, reason):
        findings = [dict(claim=f"Missing artifact {name}", command=f"test -f required-{name}")
                    for name in ("first", "second", "third")]
        answer = dict(summary="VERDICT: FAILS on the missing required artifacts", findings=findings)
        reviewer = self.root / "reviewer.py"
        reviewer.write_text("import sys\nfrom pathlib import Path\nsys.stdin.buffer.read()\n"
                            f"Path('REVIEW.json').write_text({json.dumps(answer)!r})\n")
        (self.repo / "orders").mkdir()
        (self.repo / ".gitignore").write_text(".ceo/\n")
        (self.repo / "ceo.toml").write_text("disk_floor_gb = 0\nram_floor_gb = 0\nrecheck_wait = 0\n")
        for failed_at in (1, 2):
            with self.subTest(failed_at=failed_at):
                slug = f"00{failed_at}-probe"
                order = f"orders/{slug}.md"
                (self.repo / order).write_text(test_ceo.order_text("test -f required-first"))
                self.git("add", "--", ".gitignore", "ceo.toml", order)
                self.git("commit", "-qm", "Review order")
                head = self.git("rev-parse", "HEAD")
                run = self.repo / ".ceo" / "runs" / slug
                run.mkdir(parents=True)
                (run / "result.json").write_text(json.dumps(dict(
                    state="done", head=head, order=order, title="Probe", worker="fixture", done_when_exit=0)))
                ran = subprocess.run([sys.executable, "-B", "-c", runner, str(Path(__file__).resolve().parent),
                                      order, shlex.join([sys.executable, "-B", str(reviewer)]), str(failed_at)],
                                     cwd=self.repo, capture_output=True, text=True, timeout=60,
                                     env={**os.environ, "CEO_HOME": str(self.home / "ceo")})
                saved = json.loads((run / "review.json").read_text())
                self.assertEqual((ran.returncode, saved["verdict"]), (1, "fails"), ran.stdout + ran.stderr)
                self.assertEqual((saved["summary"], saved["commit"], saved["reviewer_exit"]),
                                 (answer["summary"], head, 0))
                exits = [1] * (failed_at - 1) + [None] * (len(findings) - failed_at + 1)
                self.assertEqual(saved["findings"], [dict(row, exit=code, counts=code is not None)
                                                   for row, code in zip(findings, exits)])
                self.assertIn("no clean copy of the finished commit could be made", saved["reason"])
                self.assertIn(reason, saved["reason"])
                self.assertEqual(saved["survivors"], [])
                self.assertEqual(list((self.repo / ".ceo" / "review").iterdir()), [])
                self.assertEqual(self.git("status", "--porcelain", "-uall"), "")


if __name__ == "__main__":
    unittest.main()
